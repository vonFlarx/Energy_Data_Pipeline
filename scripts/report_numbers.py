"""Collect the numbers the report needs (read-only).

Writes docs/report/report_numbers.md with:
  * storage size and object count per S3 prefix (raw/, clean/, gold/, results/)
  * one example query per layer with run time and bytes scanned
  * v_pipeline_status (row counts, ranges, QC-flagged rows)
  * completeness, timeliness and consistency checks for §5.3
  * column lists of the Gold and result tables (appendix)

Nothing is written to AWS except Athena's own query results in athena-results/.
Run: aws sso login, then python scripts/report_numbers.py
"""

from __future__ import annotations

import datetime as dt
import sys
from pathlib import Path

import boto3
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from athena_io import ATHENA, BUCKET, DATABASE, S3, execute, read_sql  # noqa: E402

OUT = ROOT / "docs" / "report" / "report_numbers.md"
GLUE = boto3.client("glue", region_name="us-east-1")
PREFIXES = ["raw/", "clean/", "gold/", "results/"]

EXAMPLE_QUERIES = {
    "Bronze (S3 listing, no Athena)": None,
    "Silver": "SELECT zone, avg(price_eur_mwh) AS avg_price FROM swissenergy.entsoe_prices "
              "WHERE year = '2025' AND NOT qc_flag_range GROUP BY zone ORDER BY zone",
    "Silver, no partition filter": "SELECT zone, avg(price_eur_mwh) AS avg_price FROM swissenergy.entsoe_prices "
              "WHERE year(timestamp_utc) = 2025 AND NOT qc_flag_range GROUP BY zone ORDER BY zone",
    "Gold": "SELECT w.hydro_year, avg(m.premium_vs_neighbours_eur_mwh) AS premium "
            "FROM swissenergy.gold_market_weekly m JOIN swissenergy.gold_dim_week w USING (week_start) "
            "WHERE w.is_winter GROUP BY w.hydro_year ORDER BY w.hydro_year",
    "Gold view": "SELECT week_start, premium_vs_neighbours_eur_mwh, fill_end_anom_pp_totalch, gas_eu_usd_mmbtu "
                 "FROM swissenergy.v_weekly_wide WHERE week_start >= DATE '2025-10-01' ORDER BY week_start",
    "Results": "SELECT * FROM swissenergy.gold_rq1_effects WHERE season = 'winter'",
}


def md(df: pd.DataFrame) -> str:
    """Markdown table without the optional tabulate dependency."""
    cells = [[("" if pd.isna(v) else str(v)) for v in row] for row in df.itertuples(index=False)]
    lines = ["| " + " | ".join(map(str, df.columns)) + " |", "|" + "---|" * len(df.columns)]
    return "\n".join(lines + ["| " + " | ".join(r) + " |" for r in cells])


def storage() -> pd.DataFrame:
    rows = []
    for p in PREFIXES:
        size = n = 0
        for page in S3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=p):
            for o in page.get("Contents", []):
                size += o["Size"]
                n += 1
        rows.append({"prefix": p, "objects": n, "size_mb": round(size / 1e6, 1)})
    df = pd.DataFrame(rows)
    df.loc[len(df)] = {"prefix": "total", "objects": df.objects.sum(), "size_mb": round(df.size_mb.sum(), 1)}
    return df


def bronze_example() -> str:
    resp = S3.list_objects_v2(Bucket=BUCKET, Prefix="raw/sfoe/dataset=reservoir_levels/", MaxKeys=3)
    keys = [o["Key"] for o in resp.get("Contents", [])]
    return "aws s3 ls s3://%s/raw/sfoe/dataset=reservoir_levels/ --recursive\n# e.g.\n# %s" % (
        BUCKET, "\n# ".join(keys))


def examples() -> pd.DataFrame:
    rows = []
    for layer, sql in EXAMPLE_QUERIES.items():
        if sql is None:
            continue
        try:
            qid = execute(sql)
        except RuntimeError as e:
            rows.append({"layer": layer, "query": sql, "runtime_s": None, "scanned_mb": None, "note": str(e)[:80]})
            continue
        stats = ATHENA.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Statistics"]
        rows.append({"layer": layer, "query": sql,
                     "runtime_s": round(stats["EngineExecutionTimeInMillis"] / 1000, 1),
                     "scanned_mb": round(stats["DataScannedInBytes"] / 1e6, 2), "note": ""})
    return pd.DataFrame(rows)


COMPLETENESS = """
SELECT 'gold_market_weekly' AS tbl, count(*) AS weeks,
       count_if(premium_vs_neighbours_eur_mwh IS NULL) AS missing_premium,
       count_if(gas_eu_usd_mmbtu IS NULL) AS missing_gas,
       count_if(ch_price_hours < 168) AS weeks_lt_168_ch_hours
FROM swissenergy.gold_market_weekly WHERE week_start >= DATE '2015-01-05'
"""

HYDRO_COMPLETENESS = """
SELECT region, count(*) AS weeks,
       count_if(fill_end_pct IS NULL) AS missing_fill,
       count_if(snow_depth_anom_cm IS NULL) AS missing_snow_anom,
       count_if(precip_anom_mm IS NULL) AS missing_precip_anom,
       count_if(temp_anom_c IS NULL) AS missing_temp_anom
FROM swissenergy.gold_hydro_weekly WHERE week_start >= DATE '2015-01-05'
GROUP BY region ORDER BY region
"""

GAP_WEEKS = """
SELECT m.week_start, m.ch_price_hours, h.region, h.fill_end_pct IS NULL AS fill_missing,
       h.snow_depth_anom_cm IS NULL AS snow_anom_missing
FROM swissenergy.gold_market_weekly m JOIN swissenergy.gold_hydro_weekly h ON h.week_start = m.week_start
WHERE m.week_start >= DATE '2015-01-05'
  AND (m.ch_price_hours < 168 OR h.fill_end_pct IS NULL OR h.snow_depth_anom_cm IS NULL)
ORDER BY m.week_start, h.region
"""

DUPLICATES = {
    "entsoe_prices": "timestamp_utc, zone, sequence, resolution",
    "entsoe_load": "timestamp_utc, zone, resolution",
    "entsoe_generation": "timestamp_utc, zone, psr_type, direction, resolution",
    "meteoswiss_daily": "collection, station_abbr, \"date\"",
    "slf_snow_daily": "network, station_code, \"date\"",
    "sfoe_reservoirs": "week_date, region",
    "worldbank_commodities": "\"month\", commodity",
    "gold_market_weekly": "week_start",
    "gold_hydro_weekly": "week_start, region",
}


def duplicates() -> pd.DataFrame:
    rows = []
    for t, key in DUPLICATES.items():
        sql = (f"SELECT count(*) AS dup_keys FROM (SELECT {key} FROM {DATABASE}.{t} "
               f"GROUP BY {key} HAVING count(*) > 1)")
        try:
            n = int(read_sql(sql)["dup_keys"].iloc[0])
        except RuntimeError as e:
            n = f"error: {str(e)[:60]}"
        rows.append({"table": t, "natural_key": key.replace('"', ""), "duplicate_keys": n})
    return pd.DataFrame(rows)


def try_sql(sql: str) -> str:
    try:
        return md(read_sql(sql))
    except RuntimeError as e:
        return f"(query failed: {str(e)[:200]})"


def schemas() -> str:
    parts = []
    names = []
    for page in GLUE.get_paginator("get_tables").paginate(DatabaseName=DATABASE):
        names += [t["Name"] for t in page["TableList"]
                  if t["Name"].startswith("gold_") and t.get("TableType") != "VIRTUAL_VIEW"]
    for name in sorted(names):
        t = GLUE.get_table(DatabaseName=DATABASE, Name=name)["Table"]
        cols = t["StorageDescriptor"]["Columns"] + t.get("PartitionKeys", [])
        parts.append(f"**{name}** ({len(cols)} columns): "
                     + ", ".join(f"`{c['Name']}` {c['Type']}" for c in cols))
    return "\n\n".join(parts)


def main() -> int:
    now = dt.datetime.now(dt.timezone.utc)
    status = read_sql("SELECT * FROM swissenergy.v_pipeline_status")
    last = pd.to_datetime(status["last_date"].str[:10], errors="coerce")
    status["lag_days"] = (pd.Timestamp(now.date()) - last).dt.days
    status["flagged_pct"] = (100 * status["qc_flagged_rows"] / status["row_count"]).round(2)

    ex = examples()
    out = [
        f"# Report numbers ({now:%Y-%m-%d %H:%M} UTC)",
        "Generated by `scripts/report_numbers.py` (read-only). Rerun before submission.",
        "## Storage per layer (S3)", md(storage()),
        "## Example query per layer",
        "Bronze has no Athena table (raw files); it is read by listing S3:",
        "```\n" + bronze_example() + "\n```",
        md(ex[["layer", "runtime_s", "scanned_mb", "note"]]),
        "\n".join(f"- **{r.layer}:** `{r.query}`" for r in ex.itertuples()),
        "## Pipeline status (`v_pipeline_status`) with timeliness", md(status),
        "## Completeness (weeks since 2015)", try_sql(COMPLETENESS), try_sql(HYDRO_COMPLETENESS),
        "Weeks with gaps:", try_sql(GAP_WEEKS),
        "## Consistency: duplicate natural keys", md(duplicates()),
        "## Gold and result table schemas (Glue)", schemas(),
    ]
    OUT.write_text("\n\n".join(out) + "\n", encoding="utf-8")
    print(f"wrote {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
