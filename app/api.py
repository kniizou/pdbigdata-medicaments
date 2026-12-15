import json
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from delta import configure_spark_with_delta_pip
from fastapi import FastAPI, Query
from pydantic import BaseModel
from pyspark.ml import PipelineModel
from pyspark.sql import SparkSession, functions as F

projet = Path(__file__).resolve().parents[1]
delta = projet / "data" / "delta"
artefacts = projet / "artefacts"


@asynccontextmanager
async def demarrer(application: FastAPI):
    """Ouvrir une session Spark et charger le modèle au démarrage."""
    builder = (
        SparkSession.builder.master("local[2]")
        .appName("CNOPS - API")
        .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
        .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
        .config("spark.sql.shuffle.partitions", "4")
    )
    spark = configure_spark_with_delta_pip(builder).getOrCreate()
    spark.sparkContext.setLogLevel("WARN")

    try:
        application.state.spark = spark
        application.state.modele = PipelineModel.load(str(artefacts / "modele_ppv_log"))
        yield
    finally:
        spark.stop()


app = FastAPI(title="Référentiel CNOPS 2014", lifespan=demarrer)


class Medicament(BaseModel):
    dci: str
    dosage: str
    unite_dosage: str
    forme: str
    presentation: str


@app.get("/kpi")
def lire_kpi():
    ligne = app.state.spark.read.format("delta").load(str(delta / "gold_kpi")).first()
    return ligne.asDict()


@app.get("/metriques")
def lire_metriques():
    return json.loads((artefacts / "metriques_log.json").read_text(encoding="utf-8"))


@app.post("/prediction")
def predire(medicament: Medicament):
    # Reprendre la normalisation appliquée aux données d'entraînement.
    valeurs = {
        nom: (valeur.strip() if nom == "dosage" else valeur.strip().upper())
        or "NON RENSEIGNE"
        for nom, valeur in medicament.model_dump().items()
    }
    entree = app.state.spark.createDataFrame([valeurs])
    ligne = app.state.modele.transform(entree).select("prediction").first()
    return {"ppv_estime_dh": round(ligne.prediction, 2)}


@app.get("/prix-par-type")
def lire_prix_par_type():
    tableau = app.state.spark.read.format("delta").load(
        str(delta / "gold_prix_par_type")
    )
    return [ligne.asDict() for ligne in tableau.orderBy("type_medicament").collect()]


@app.get("/medicaments")
def rechercher_medicaments(
    recherche: str = "",
    type_medicament: Literal["P", "G"] | None = None,
    limite: int = Query(default=50, ge=1, le=200),
):
    tableau = app.state.spark.read.format("delta").load(
        str(delta / "silver_medicaments")
    )
    terme = recherche.strip().upper()

    if terme:
        tableau = tableau.where(
            F.col("nom").contains(terme)
            | F.col("dci").contains(terme)
            | F.col("code").contains(terme)
        )
    if type_medicament:
        tableau = tableau.where(F.col("princeps_generique") == type_medicament)

    lignes = (
        tableau.select(
            "code", "nom", "dci", "dosage", "unite_dosage", "forme",
            "presentation", "princeps_generique", "ppv", "ppv_exploitable",
        )
        .orderBy("nom", "code")
        .limit(limite)
        .collect()
    )
    return [ligne.asDict() for ligne in lignes]


@app.get("/predictions-test")
def lire_predictions_test():
    tableau = app.state.spark.read.format("delta").load(
        str(delta / "gold_predictions_log")
    )
    return [ligne.asDict() for ligne in tableau.collect()]


from app.flux import routeur as routeur_flux

app.include_router(routeur_flux)
