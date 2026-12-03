"""The PySpark gold table and the DuckDB metrics must agree. Skipped when PySpark is not installed."""
import subprocess
import sys

import pytest

pytest.importorskip("pyspark")
import duckdb  # noqa: E402

from field_analytics import metrics  # noqa: E402
from field_analytics.access import Access  # noqa: E402
from field_analytics.config import DATA_FILE, ROOT  # noqa: E402


def test_gold_table_totals_match_the_metric_layer(tmp_path):
    target = tmp_path / "gold"
    subprocess.run([sys.executable, str(ROOT / "databricks" / "build_gold_production.py"), str(DATA_FILE), str(target)], check=True, cwd=ROOT)
    spark_rows = duckdb.sql(
        f"select site, shift, round(sum(tons_dry), 2) from read_parquet('{target}/*.parquet') group by all order by all"
    ).fetchall()
    ours = metrics.query_metric(Access.for_role("operations_manager"), "production_tons", "2026-09-01", "2026-09-30", ["site", "shift"])
    assert [(r["site"], r["shift"]) for r in ours] == [(s, sh) for s, sh, _ in spark_rows]
    for r, (_, _, tons) in zip(ours, spark_rows):
        assert r["value"] == pytest.approx(tons, abs=0.02)
