from pathlib import Path

from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession

projet = Path(__file__).resolve().parents[1]
bronze = projet / "data" / "delta" / "bronze_medicaments"
silver = projet / "data" / "delta" / "silver_medicaments"

builder = (
    SparkSession.builder.master("local[2]")
    .appName("CNOPS - Préparation Silver")
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    .config("spark.sql.shuffle.partitions", "4")
)
spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("WARN")

try:
    source = spark.read.format("delta").load(str(bronze))
    source.createOrReplaceTempView("medicaments_bruts")
    print(f"Lignes Bronze : {source.count()}")

    # Dédupliquer les lignes complètes, en conservant les codes distincts.
    medicaments = spark.sql("""
        WITH normalises AS (
            SELECT DISTINCT
                NULLIF(TRIM(CODE), '') AS code,
                NULLIF(UPPER(TRIM(NOM)), '') AS nom,
                NULLIF(UPPER(TRIM(DCI1)), '') AS dci,
                NULLIF(TRIM(DOSAGE1), '') AS dosage,
                NULLIF(UPPER(TRIM(UNITE_DOSAGE1)), '') AS unite_dosage,
                NULLIF(UPPER(TRIM(FORME)), '') AS forme,
                NULLIF(UPPER(TRIM(PRESENTATION)), '') AS presentation,
                NULLIF(TRIM(PPV), '') AS ppv_brut,
                NULLIF(TRIM(PH), '') AS ph_brut,
                NULLIF(TRIM(PRIX_BR), '') AS prix_br_brut,
                NULLIF(UPPER(TRIM(PRINCEPS_GENERIQUE)), '') AS princeps_generique,
                NULLIF(TRIM(TAUX_REMBOURSEMENT), '') AS taux_remboursement
            FROM medicaments_bruts
        ),
        prix_convertis AS (
            SELECT
                *,
                TRY_CAST(REPLACE(ppv_brut, ',', '.') AS DECIMAL(14, 2)) AS ppv,
                TRY_CAST(REPLACE(ph_brut, ',', '.') AS DECIMAL(14, 2)) AS ph,
                TRY_CAST(REPLACE(prix_br_brut, ',', '.') AS DECIMAL(14, 2)) AS prix_br
            FROM normalises
        )
        SELECT *, COALESCE(ppv > 0, FALSE) AS ppv_exploitable
        FROM prix_convertis
    """)

    medicaments.write.format("delta").mode("overwrite").save(str(silver))
    spark.read.format("delta").load(str(silver)).createOrReplaceTempView("medicaments_silver")

    spark.sql("""
        SELECT
            COUNT(*) AS lignes_silver,
            COUNT_IF(ppv_exploitable) AS ppv_exploitables,
            COUNT_IF(ppv = 0) AS ppv_nuls,
            COUNT_IF(ppv < 0) AS ppv_negatifs,
            COUNT_IF(ppv_brut IS NULL) AS ppv_manquants,
            COUNT_IF(ppv_brut IS NOT NULL AND ppv IS NULL) AS ppv_illisibles
        FROM medicaments_silver
    """).show()
finally:
    spark.stop()
