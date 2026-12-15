from pathlib import Path

from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession
from pyspark.sql.types import StringType, StructField, StructType

projet = Path(__file__).resolve().parents[1]
entree = projet / "data" / "entree_flux"
bronze = projet / "data" / "delta" / "bronze_medicaments"
checkpoint = projet / "data" / "checkpoints" / "bronze_medicaments"

colonnes = [
    "CODE", "NOM", "DCI1", "DOSAGE1", "UNITE_DOSAGE1", "FORME",
    "PRESENTATION", "PPV", "PH", "PRIX_BR",
    "PRINCEPS_GENERIQUE", "TAUX_REMBOURSEMENT",
]
schema = StructType([StructField(nom, StringType(), True) for nom in colonnes])

builder = (
    SparkSession.builder.master("local[2]")
    .appName("CNOPS - Ingestion Bronze")
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
)
spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("WARN")

try:
    lots = (
        spark.readStream
        .schema(schema)
        .option("header", "true")
        .option("enforceSchema", "false")
        .option("maxFilesPerTrigger", 1)
        .csv(str(entree))
    )

    # Traiter les lots présents, puis s'arrêter en conservant le checkpoint.
    requete = (
        lots.writeStream
        .format("delta")
        .outputMode("append")
        .option("checkpointLocation", str(checkpoint))
        .trigger(availableNow=True)
        .start(str(bronze))
    )
    requete.awaitTermination()

    for lot in requete.recentProgress:
        if lot["numInputRows"] > 0:
            print(f"Micro-lot {lot['batchId']} : {lot['numInputRows']} lignes")

    total = spark.read.format("delta").load(str(bronze)).count()
    print(f"Total Bronze : {total} lignes")
finally:
    spark.stop()
