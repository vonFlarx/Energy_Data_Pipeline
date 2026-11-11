"""Silver -> Gold transformation Lambda (Task 3.1, RQ3).

Rebuilds all Gold tables by running silver_to_gold.sql statement by
statement in Athena (CTAS), then (re)creates the views of
athena_schema_setup.sql and runs the verification checks. The SQL files are
the source of truth for tables, views and their rules; this module only
executes them.

Triggered by swissenergy-bronze-to-silver after every run that wrote Silver
rows (asynchronous invoke, so failed runs are retried by Lambda). Locally:
``python scripts/build_gold.py``.

* Before each CTAS the table's S3 location is emptied, because Athena
  refuses to write into a non-empty location. Gold is fully rebuildable from
  Silver, so nothing is lost; only paths below ``gold/`` are ever deleted.
* A failing check raises, so the run shows up as an error in CloudWatch.

Event (all optional)
--------------------
{"check_only": true}     # skip the build, run the checks only
{"trigger": "silver", "tables": [...]}  # set by bronze_to_silver, logged only
"""

from __future__ import annotations

import logging
import os
import re
import time
from pathlib import Path

import boto3

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

BUCKET = os.environ.get("BUCKET", "swissenergy-dl-353400075932")
DATABASE = os.environ.get("GLUE_DATABASE", "swissenergy")
REGION = os.environ.get("AWS_REGION", "us-east-1")
# executed in this order: Gold tables first, then the views on top of them
SQL_FILES = [Path(__file__).with_name("silver_to_gold.sql"),
             Path(__file__).with_name("athena_schema_setup.sql")]
RESULTS = f"s3://{BUCKET}/athena-results/"
GOLD_PREFIX = "gold/"

ATHENA = boto3.client("athena", region_name=REGION)
S3 = boto3.client("s3", region_name=REGION)

# name -> (query, expectation). "zero": the single value must be 0;
# "info": the result is only logged.
CHECKS = {
    "duplicate weeks in gold_dim_week": (
        "SELECT count(*) FROM (SELECT week_start FROM swissenergy.gold_dim_week "
        "GROUP BY 1 HAVING count(*) > 1)", "zero"),
    "duplicate weeks in gold_market_weekly": (
        "SELECT count(*) FROM (SELECT week_start FROM swissenergy.gold_market_weekly "
        "GROUP BY 1 HAVING count(*) > 1)", "zero"),
    "duplicate week x region in gold_hydro_weekly": (
        "SELECT count(*) FROM (SELECT week_start, region FROM swissenergy.gold_hydro_weekly "
        "GROUP BY 1, 2 HAVING count(*) > 1)", "zero"),
    "complete weeks since 2015 without 168 CH price hours": (
        "SELECT count(*) FROM swissenergy.gold_market_weekly m "
        "JOIN swissenergy.gold_dim_week w ON w.week_start = m.week_start "
        "WHERE w.is_complete AND m.week_start >= DATE '2015-01-05' "
        "AND coalesce(m.ch_price_hours, 0) <> 168", "zero"),
    # views: also fail loudly if a view is stale or broken
    "v_weekly_wide rows minus complete Gold weeks since 2015": (
        "SELECT (SELECT count(*) FROM swissenergy.v_weekly_wide) - "
        "(SELECT count(*) FROM swissenergy.gold_dim_week "
        "WHERE is_complete AND week_start >= DATE '2015-01-05')", "zero"),
    "duplicate weeks in v_weekly_wide": (
        "SELECT count(*) FROM (SELECT week_start FROM swissenergy.v_weekly_wide "
        "GROUP BY 1 HAVING count(*) > 1)", "zero"),
    "v_hydro_regional_wide rows minus gold_dim_week rows": (
        "SELECT (SELECT count(*) FROM swissenergy.v_hydro_regional_wide) - "
        "(SELECT count(*) FROM swissenergy.gold_dim_week)", "zero"),
    "v_rq2_reservoir rows minus gold_hydro_weekly rows": (
        "SELECT (SELECT count(*) FROM swissenergy.v_rq2_reservoir) - "
        "(SELECT count(*) FROM swissenergy.gold_hydro_weekly)", "zero"),
    "row counts": (
        "SELECT 'dim_week', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_dim_week UNION ALL "
        "SELECT 'market_weekly', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_market_weekly UNION ALL "
        "SELECT 'hydro_weekly', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_hydro_weekly", "info"),
}


def statements(sql: str) -> list[str]:
    """Split the SQL file into statements. Comment lines never contain ';'
    (kept that way on purpose), so splitting on ';' is safe."""
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def run_query(sql: str) -> list[list[str]]:
    qid = ATHENA.start_query_execution(
        QueryString=sql, QueryExecutionContext={"Database": DATABASE},
        ResultConfiguration={"OutputLocation": RESULTS})["QueryExecutionId"]
    while True:
        status = ATHENA.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = status["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(2)
    if state != "SUCCEEDED":
        raise RuntimeError(f"{state}: {status['Status'].get('StateChangeReason')} | {sql[:300]}")
    stats = status.get("Statistics", {})
    LOG.info("    ok in %.0f s, %.0f MB scanned",
             stats.get("TotalExecutionTimeInMillis", 0) / 1000,
             stats.get("DataScannedInBytes", 0) / 1e6)
    if status["StatementType"] != "DML":
        return []
    rows = []
    for page in ATHENA.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        for r in page["ResultSet"]["Rows"]:
            rows.append([c.get("VarCharValue", "") for c in r["Data"]])
    return rows[1:]  # drop the header row


def empty_location(sql: str) -> int:
    """Delete everything under the CTAS external_location (only below gold/)."""
    m = re.search(r"external_location\s*=\s*'s3://([^/]+)/([^']+)'", sql)
    if not m:
        return 0
    bucket, prefix = m.group(1), m.group(2)
    if bucket != BUCKET or not prefix.startswith(GOLD_PREFIX) or prefix == GOLD_PREFIX:
        raise ValueError(f"refusing to empty s3://{bucket}/{prefix} (not a Gold table location)")
    deleted = 0
    for page in S3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            S3.delete_objects(Bucket=bucket, Delete={"Objects": keys})
            deleted += len(keys)
    LOG.info("    emptied s3://%s/%s (%d objects)", bucket, prefix, deleted)
    return deleted


def build() -> int:
    stmts = [s for f in SQL_FILES for s in statements(f.read_text(encoding="utf-8"))]
    for sql in stmts:
        LOG.info("> %s", " ".join(sql.split())[:90])
        if sql.upper().startswith("CREATE TABLE"):
            empty_location(sql)
        run_query(sql)
    return len(stmts)


def check() -> dict:
    """Run all checks; returns {name: value or rows}. Raises if a check fails."""
    results, failed = {}, []
    for name, (sql, expect) in CHECKS.items():
        LOG.info("> check: %s", name)
        rows = run_query(sql)
        if expect == "zero":
            value = int(rows[0][0])
            results[name] = value
            LOG.info("    %s: %d", "PASS" if value == 0 else "FAIL", value)
            if value:
                failed.append(name)
        else:
            results[name] = [" | ".join(r) for r in rows]
            for r in results[name]:
                LOG.info("    %s", r)
    if failed:
        raise RuntimeError(f"Gold checks failed: {failed}")
    return results


def lambda_handler(event, context):
    event = event or {}
    LOG.info("Start: %s", event)
    started = time.time()
    built = 0 if event.get("check_only") else build()
    results = check()
    LOG.info("Gold done in %.0fs", time.time() - started)
    return {"statements": built, "checks": results}
