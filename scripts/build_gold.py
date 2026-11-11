"""Build (or rebuild) the Gold layer from Silver with Athena (Task 3.1).

Runs transformations/silver_to_gold.sql statement by statement, in order.
Before each CTAS the table's S3 location is emptied, because Athena refuses
to write into a non-empty location. Gold is fully rebuildable from Silver,
so nothing is lost; the script only ever deletes under ``gold/``.
Afterwards it runs the verification queries (duplicate keys, price
coverage) and prints row counts.

Credentials come from the default boto3 chain: locally the SSO profile
(``aws sso login``), in CI environment variables.

Usage:
    python scripts/build_gold.py              # rebuild all Gold tables + checks
    python scripts/build_gold.py --check-only # checks only
"""

from __future__ import annotations

import argparse
import re
import sys
import time
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
REGION = "us-east-1"
BUCKET = "swissenergy-dl-353400075932"
GLUE_DATABASE = "swissenergy"
SQL_FILE = ROOT / "transformations" / "silver_to_gold.sql"
RESULTS = f"s3://{BUCKET}/athena-results/"
GOLD_PREFIX = "gold/"

ATHENA = boto3.client("athena", region_name=REGION)
S3 = boto3.client("s3", region_name=REGION)

# name -> (query, expectation). Expectation: rows of the result must all be 0
# ("zero") or the result is only printed ("info").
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
    "row counts": (
        "SELECT 'dim_week', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_dim_week UNION ALL "
        "SELECT 'market_weekly', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_market_weekly UNION ALL "
        "SELECT 'hydro_weekly', count(*), CAST(min(week_start) AS varchar), CAST(max(week_start) AS varchar) "
        "FROM swissenergy.gold_hydro_weekly", "info"),
    "winter premium vs. neighbours by hydro year (EUR/MWh)": (
        "SELECT w.hydro_year, round(avg(m.premium_vs_neighbours_eur_mwh), 1), "
        "round(avg(m.price_ch_eur_mwh), 1), round(avg(m.gas_eu_usd_mmbtu), 1) "
        "FROM swissenergy.gold_market_weekly m "
        "JOIN swissenergy.gold_dim_week w ON w.week_start = m.week_start "
        "WHERE w.is_winter GROUP BY 1 ORDER BY 1", "info"),
}


def statements(sql: str) -> list[str]:
    """Split the SQL file into statements. Comment lines never contain ';'
    (kept that way on purpose), so splitting on ';' is safe."""
    body = "\n".join(line for line in sql.splitlines() if not line.lstrip().startswith("--"))
    return [s.strip() for s in body.split(";") if s.strip()]


def run_query(sql: str) -> list[list[str]]:
    qid = ATHENA.start_query_execution(
        QueryString=sql, QueryExecutionContext={"Database": GLUE_DATABASE},
        ResultConfiguration={"OutputLocation": RESULTS})["QueryExecutionId"]
    while True:
        status = ATHENA.get_query_execution(QueryExecutionId=qid)["QueryExecution"]
        state = status["Status"]["State"]
        if state in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(2)
    if state != "SUCCEEDED":
        raise RuntimeError(f"{state}: {status['Status'].get('StateChangeReason')}\n{sql[:300]}")
    stats = status.get("Statistics", {})
    print(f"    ok in {stats.get('TotalExecutionTimeInMillis', 0) / 1000:.0f} s, "
          f"{stats.get('DataScannedInBytes', 0) / 1e6:.0f} MB scanned")
    if status["StatementType"] != "DML":
        return []
    rows = []
    for page in ATHENA.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        for r in page["ResultSet"]["Rows"]:
            rows.append([c.get("VarCharValue", "") for c in r["Data"]])
    return rows[1:]  # drop the header row


def empty_location(sql: str) -> None:
    """Delete everything under the CTAS external_location (only below gold/)."""
    m = re.search(r"external_location\s*=\s*'s3://([^/]+)/([^']+)'", sql)
    if not m:
        return
    bucket, prefix = m.group(1), m.group(2)
    if bucket != BUCKET or not prefix.startswith(GOLD_PREFIX) or prefix == GOLD_PREFIX:
        raise ValueError(f"refusing to empty s3://{bucket}/{prefix} (not a Gold table location)")
    deleted = 0
    for page in S3.get_paginator("list_objects_v2").paginate(Bucket=bucket, Prefix=prefix):
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        if keys:
            S3.delete_objects(Bucket=bucket, Delete={"Objects": keys})
            deleted += len(keys)
    print(f"    emptied s3://{bucket}/{prefix} ({deleted} objects)")


def build() -> None:
    for sql in statements(SQL_FILE.read_text(encoding="utf-8")):
        print(f"> {' '.join(sql.split())[:90]}")
        if sql.upper().startswith("CREATE TABLE"):
            empty_location(sql)
        run_query(sql)


def check() -> bool:
    ok = True
    for name, (sql, expect) in CHECKS.items():
        print(f"> check: {name}")
        rows = run_query(sql)
        if expect == "zero":
            value = int(rows[0][0])
            ok &= value == 0
            print(f"    {'PASS' if value == 0 else 'FAIL'}: {value}")
        else:
            for r in rows:
                print("    " + " | ".join(r))
    return ok


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    if not args.check_only:
        build()
    return 0 if check() else 1


if __name__ == "__main__":
    sys.exit(main())
