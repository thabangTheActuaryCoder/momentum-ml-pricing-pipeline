"""
Fabric Notebook: transform_pricing_data

Runs inside the Actuarial-Analytics workspace after the S3-to-Lakehouse
pipeline copies raw files.  Reads raw Parquet from Files/, cleans and
enriches the data, and writes curated Delta tables that the SQL analytics
endpoint exposes to Power BI.

Tables created / updated:
    Tables/prices       — one row per priced policy per run
    Tables/errors       — pricing failures for investigation
    Tables/run_summary  — one row per pipeline run (for the health tile)
"""

# -- Fabric notebooks run on Spark; PySpark is available by default --------

from pyspark.sql import SparkSession
from pyspark.sql import functions as F
from pyspark.sql.types import (
    DecimalType,
    DateType,
    IntegerType,
    StringType,
    StructField,
    StructType,
    TimestampType,
)

spark = SparkSession.builder.getOrCreate()

LAKEHOUSE = "abfss://Actuarial-Analytics@onelake.dfs.fabric.microsoft.com/GroupPricing.Lakehouse"

# ---------------------------------------------------------------------------
# 1.  Prices — raw CSV → curated Delta
# ---------------------------------------------------------------------------

prices_schema = StructType([
    StructField("policy_id", StringType()),
    StructField("group_name", StringType()),
    StructField("cover_amount", IntegerType()),
    StructField("rate_per_thousand", DecimalType(10, 4)),
    StructField("annual_premium", DecimalType(14, 2)),
    StructField("renewal_date", DateType()),
    StructField("rate_version", StringType()),
    StructField("priced_at", TimestampType()),
    StructField("status", StringType()),
])

prices_raw = (
    spark.read
    .schema(prices_schema)
    .parquet(f"{LAKEHOUSE}/Files/raw/prices/")
)

# Extract the run_date from the Hive-style partition path
# (the Copy activity preserves the run_date=YYYY-MM-DD folder structure)
prices = (
    prices_raw
    .withColumn("_input_file", F.input_file_name())
    .withColumn(
        "run_date",
        F.regexp_extract("_input_file", r"run_date=(\d{4}-\d{2}-\d{2})", 1).cast(DateType()),
    )
    .drop("_input_file")
    # Province lookup — enrich for dashboard slicing
    .withColumn(
        "province",
        F.when(F.col("policy_id").contains("0012"), "Limpopo")
         .when(F.col("policy_id").contains("0045"), "Western Cape")
         .when(F.col("policy_id").contains("0078"), "Gauteng")
         .when(F.col("policy_id").contains("0091"), "KwaZulu-Natal")
         .when(F.col("policy_id").contains("0103"), "Free State")
         .otherwise("Unknown"),
    )
    # Premium per life (useful for benchmarking)
    .withColumn("premium_per_thousand_cover", F.col("annual_premium") / (F.col("cover_amount") / 1000))
)

(
    prices.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .option("mergeSchema", "true")
    .save(f"{LAKEHOUSE}/Tables/prices")
)

print(f"Wrote {prices.count()} rows to Tables/prices")

# ---------------------------------------------------------------------------
# 2.  Errors — raw JSON → curated Delta
# ---------------------------------------------------------------------------

try:
    errors_raw = spark.read.parquet(f"{LAKEHOUSE}/Files/raw/errors/")
    errors = (
        errors_raw
        .withColumn("_input_file", F.input_file_name())
        .withColumn(
            "run_date",
            F.regexp_extract("_input_file", r"run_date=(\d{4}-\d{2}-\d{2})", 1).cast(DateType()),
        )
        .drop("_input_file")
    )
    (
        errors.write
        .format("delta")
        .mode("overwrite")
        .option("overwriteSchema", "true")
        .save(f"{LAKEHOUSE}/Tables/errors")
    )
    print(f"Wrote {errors.count()} rows to Tables/errors")
except Exception:
    print("No error files found — skipping Tables/errors")

# ---------------------------------------------------------------------------
# 3.  Run summary — one row per pipeline run
# ---------------------------------------------------------------------------

manifests_raw = spark.read.parquet(f"{LAKEHOUSE}/Files/raw/manifests/")

run_summary = (
    manifests_raw
    .withColumn("run_date", F.col("run_date").cast(DateType()))
    .withColumn("ok_count", F.col("ok_count").cast(IntegerType()))
    .withColumn("error_count", F.col("error_count").cast(IntegerType()))
    .withColumn("total_policies", F.col("total_policies").cast(IntegerType()))
    .select(
        "run_date",
        "run_timestamp",
        "total_policies",
        "ok_count",
        "error_count",
        "output_key",
    )
    .withColumn("success_rate", F.col("ok_count") / F.col("total_policies") * 100)
)

(
    run_summary.write
    .format("delta")
    .mode("overwrite")
    .option("overwriteSchema", "true")
    .save(f"{LAKEHOUSE}/Tables/run_summary")
)

print(f"Wrote {run_summary.count()} rows to Tables/run_summary")

# ---------------------------------------------------------------------------
# Done — the SQL analytics endpoint now exposes these three tables
# ---------------------------------------------------------------------------

print("\nTransformation complete. Tables available via SQL endpoint:")
print("  - GroupPricing.prices")
print("  - GroupPricing.errors")
print("  - GroupPricing.run_summary")
