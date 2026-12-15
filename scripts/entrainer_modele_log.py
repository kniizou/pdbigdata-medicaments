import json
from pathlib import Path

from delta import configure_spark_with_delta_pip
from pyspark.ml import Pipeline
from pyspark.ml.evaluation import RegressionEvaluator
from pyspark.ml.feature import OneHotEncoder, SQLTransformer, StringIndexer, VectorAssembler
from pyspark.ml.regression import LinearRegression, RandomForestRegressor
from pyspark.ml.tuning import CrossValidator, ParamGridBuilder
from pyspark.sql import SparkSession, functions as F

projet = Path(__file__).resolve().parents[1]
silver = projet / "data" / "delta" / "silver_medicaments"
sortie = projet / "artefacts"
sortie.mkdir(exist_ok=True)

builder = (
    SparkSession.builder.master("local[2]")
    .appName("CNOPS - Estimation du PPV")
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    .config("spark.sql.shuffle.partitions", "4")
)
spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("WARN")

variables = ["dci", "dosage", "unite_dosage", "forme", "presentation"]
indices = [f"{colonne}_indice" for colonne in variables]
vecteurs = [f"{colonne}_vecteur" for colonne in variables]


def mesurer(predictions):
    """Calcule les erreurs en DH et le coefficient R²."""
    return {
        metrique: RegressionEvaluator(
            labelCol="prix_reel",
            predictionCol="prediction",
            metricName=metrique,
        ).evaluate(predictions)
        for metrique in ("mae", "rmse", "r2")
    }


try:
    donnees = (
        spark.read.format("delta").load(str(silver))
        .where("ppv_exploitable")
        .select("code", "nom", *variables, F.col("ppv").cast("double").alias("prix_reel"))
        .fillna("NON RENSEIGNE", subset=variables)
        .withColumn("prix_log", F.log1p("prix_reel"))
        .withColumn("groupe", F.coalesce("nom", "code"))
        .withColumn("separation", F.pmod(F.xxhash64("groupe"), F.lit(100)))
        .withColumn("pli", F.pmod(F.xxhash64("groupe", F.lit("cv")), F.lit(3)).cast("int"))
    )

    train = donnees.where("separation < 80").cache()
    test = donnees.where("separation >= 80").cache()
    effectifs = {"train": train.count(), "test": test.count()}
    print(f"Entraînement : {effectifs['train']} | Test : {effectifs['test']}", flush=True)

    mediane = train.approxQuantile("prix_reel", [0.5], 0.0)[0]
    resultats = {
        "reference_mediane": {"test": mesurer(test.withColumn("prediction", F.lit(mediane)))}
    }

    lineaire = LinearRegression(labelCol="prix_log", predictionCol="prediction_log", maxIter=30)
    foret = RandomForestRegressor(labelCol="prix_log", predictionCol="prediction_log", numTrees=30, seed=42)
    candidats = [
        ("regression_lineaire", lineaire, ParamGridBuilder().addGrid(lineaire.regParam, [0.1, 1.0]).build()),
        ("foret_aleatoire", foret, ParamGridBuilder().addGrid(foret.maxDepth, [4, 7]).build()),
    ]
    evaluateur = RegressionEvaluator(labelCol="prix_reel", metricName="mae")
    meilleur_nom = None
    meilleur_modele = None
    meilleure_mae_cv = float("inf")

    for nom, estimateur, grille in candidats:
        print(f"Validation croisée : {nom}", flush=True)
        pipeline = Pipeline(stages=[
            StringIndexer(inputCols=variables, outputCols=indices, handleInvalid="keep"),
            OneHotEncoder(inputCols=indices, outputCols=vecteurs),
            VectorAssembler(inputCols=vecteurs, outputCol="features"),
            estimateur,
            # Revenir en dirhams pour l'évaluation et la prédiction.
            SQLTransformer(statement="""
                SELECT *, GREATEST(0.0, EXP(prediction_log) - 1.0) AS prediction
                FROM __THIS__
            """),
        ])
        validation = CrossValidator(
            estimator=pipeline,
            estimatorParamMaps=grille,
            evaluator=evaluateur,
            numFolds=3,
            foldCol="pli",
            parallelism=1,
        ).fit(train)

        mae_cv = min(validation.avgMetrics)
        resultats[nom] = {"mae_validation_croisee": mae_cv}
        if mae_cv < meilleure_mae_cv:
            meilleure_mae_cv = mae_cv
            meilleur_nom = nom
            meilleur_modele = validation.bestModel

        resultats[nom]["test"] = mesurer(validation.bestModel.transform(test))

    meilleur_modele.write().overwrite().save(str(sortie / "modele_ppv_log"))
    (
        meilleur_modele.transform(test)
        .select("code", "nom", "prix_reel", "prediction")
        .write.format("delta").mode("overwrite")
        .save(str(projet / "data" / "delta" / "gold_predictions_log"))
    )

    bilan = {
        "effectifs": effectifs,
        "meilleur_modele_selon_mae_cv": meilleur_nom,
        "modeles": resultats,
    }
    texte = json.dumps(bilan, ensure_ascii=False, indent=2)
    (sortie / "metriques_log.json").write_text(texte + "\n", encoding="utf-8")
    print(texte)
finally:
    spark.stop()
