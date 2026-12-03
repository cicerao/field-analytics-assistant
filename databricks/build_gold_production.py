# Databricks notebook source
# MAGIC %md
# MAGIC # Gold table: production by day, shift, site, and machine
# MAGIC
# MAGIC The same rules as `semantic/metrics.yaml`, written in PySpark. On Databricks this
# MAGIC writes a Delta table that Power BI and the MCP server can both read, so the report
# MAGIC and the assistant start from one table. Locally it writes Parquet to `out/`.

# COMMAND ----------
import sys

from pyspark.sql import SparkSession
from pyspark.sql import functions as F

spark = SparkSession.builder.appName("gold_production").getOrCreate()
on_databricks = "DATABRICKS_RUNTIME_VERSION" in __import__("os").environ

source = sys.argv[1] if len(sys.argv) > 1 else "data/machine_hours.csv"
target = sys.argv[2] if len(sys.argv) > 2 else ("main.field.gold_production" if on_databricks else "out/gold_production")

# COMMAND ----------
raw = (
    spark.read.option("header", True).csv(source)
    .select(
        F.to_timestamp("ts").alias("ts"),
        "site",
        "machine_id",
        F.col("tons_wet").cast("double").alias("tons_wet"),
        F.col("moisture_pct").cast("double").alias("moisture_pct"),
        F.col("downtime_min").cast("int").alias("downtime_min"),
    )
)

# Production day runs 06:00 to 06:00, so hours after midnight stay with the night shift that started them.
hourly = (
    raw.withColumn("production_day", F.to_date(F.col("ts") - F.expr("INTERVAL 6 HOURS")))
    .withColumn("shift", F.when((F.hour("ts") >= 6) & (F.hour("ts") < 18), "day").otherwise("night"))
    .withColumn("tons_dry", F.col("tons_wet") * (1 - F.col("moisture_pct") / 100))
    .withColumn("running_hours", (60 - F.col("downtime_min")) / 60)
)

gold = hourly.groupBy("production_day", "shift", "site", "machine_id").agg(
    F.sum("tons_dry").alias("tons_dry"),
    F.sum("running_hours").alias("running_hours"),
    F.sum("downtime_min").alias("downtime_min"),
    F.count("*").alias("scheduled_hours"),
)

# COMMAND ----------
if on_databricks:
    gold.write.format("delta").mode("overwrite").partitionBy("production_day").saveAsTable(target)
else:
    gold.write.mode("overwrite").parquet(target)

print(f"wrote {gold.count()} rows to {target}")
