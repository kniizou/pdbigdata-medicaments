from pathlib import Path

from delta import configure_spark_with_delta_pip
from pyspark.sql import SparkSession

projet = Path(__file__).resolve().parents[1]
delta = projet / "data" / "delta"

builder = (
    SparkSession.builder.master("local[2]")
    .appName("CNOPS - Indicateurs Gold")
    .config("spark.sql.extensions", "io.delta.sql.DeltaSparkSessionExtension")
    .config("spark.sql.catalog.spark_catalog", "org.apache.spark.sql.delta.catalog.DeltaCatalog")
    .config("spark.sql.shuffle.partitions", "4")
)
spark = configure_spark_with_delta_pip(builder).getOrCreate()
spark.sparkContext.setLogLevel("WARN")

try:
    medicaments = spark.read.format("delta").load(str(delta / "silver_medicaments"))
    medicaments.createOrReplaceTempView("medicaments")

    kpi = spark.sql("""
        SELECT
            COUNT(*) AS nombre_fiches,
            COUNT(DISTINCT code) AS nombre_codes_distincts,
            COUNT_IF(ppv_exploitable) AS nombre_ppv_exploitables,
            COUNT_IF(princeps_generique = 'G') AS nombre_fiches_generiques,
            ROUND(
                100.0 * COUNT_IF(princeps_generique = 'G')
                / NULLIF(COUNT_IF(princeps_generique IN ('P', 'G')), 0),
                2
            ) AS part_generiques_parmi_types_connus_pct,
            ROUND(AVG(CASE WHEN ppv_exploitable THEN ppv END), 2)
                AS ppv_moyen_dh,
            ROUND(PERCENTILE_APPROX(CASE WHEN ppv_exploitable THEN ppv END, 0.5), 2)
                AS ppv_median_dh
        FROM medicaments
    """)

    prix_par_type = spark.sql("""
        SELECT
            CASE princeps_generique
                WHEN 'P' THEN 'Princeps'
                WHEN 'G' THEN 'Générique'
                ELSE 'Type non renseigné ou autre'
            END AS type_medicament,
            COUNT(*) AS nombre_fiches,
            COUNT_IF(ppv_exploitable) AS nombre_ppv_exploitables,
            ROUND(AVG(CASE WHEN ppv_exploitable THEN ppv END), 2)
                AS ppv_moyen_dh,
            ROUND(PERCENTILE_APPROX(CASE WHEN ppv_exploitable THEN ppv END, 0.5), 2)
                AS ppv_median_dh
        FROM medicaments
        GROUP BY 1
        ORDER BY nombre_fiches DESC
    """)

    for nom, tableau in {
        "gold_kpi": kpi,
        "gold_prix_par_type": prix_par_type,
    }.items():
        tableau.write.format("delta").mode("overwrite").save(str(delta / nom))
        print(f"\nTable écrite : {nom}")
        tableau.show(truncate=False, vertical=(nom == "gold_kpi"))
finally:
    spark.stop()
