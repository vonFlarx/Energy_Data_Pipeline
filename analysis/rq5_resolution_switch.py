"""RQ5: what did the switch from 60- to 15-minute day-ahead products do to the
pipeline, and did it cause aggregate drift?

Switch dates in our data (delivery days): DE_LU and FR 2025-10-01 (SDAC go-live),
CH 2026-11-04 (first 15-minute auction 2026-11-03); IT_NORD rows are published
as PT15M from 2025-01-01.

Measured here (read-only, Silver/Gold via Athena and CloudWatch metrics):
1. Resolution timeline per zone and dataset: first/last interval, row count.
2. Overlap: hours that exist as PT60M and PT15M at the same time, and how far
   the hourly value differs from the mean of its four quarter hours.
3. Aggregate drift: weekly price as built in Gold (duration-weighted, finest
   resolution wins) vs. a naive row-count average over all rows, for the
   8 weeks before and after each switch. The naive version is what the
   pipeline would produce without `duration_minutes`.
4. Gold coverage: complete weeks with exactly 168 CH price hours (the Gold
   build check) before and after the CH switch.
5. Failed runs: CloudWatch Errors / Invocations of the ENTSO-E, Silver and
   Gold Lambdas per day around the CH switch.

Outputs
    analysis/rq5_results.md    summary (committed, regenerated)

Usage:
    python analysis/rq5_resolution_switch.py
"""

from __future__ import annotations

import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import boto3
import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from athena_io import read_sql  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS_MD = HERE / "rq5_results.md"
SWITCHES = {"DE": "2025-10-01", "FR": "2025-10-01", "CH": "2026-11-04"}
FUNCTIONS = ["swissenergy-entsoe-ingest", "swissenergy-bronze-to-silver", "swissenergy-silver-to-gold"]

TIMELINE_SQL = """
SELECT 'prices' AS dataset, IF(zone IN ('DE_LU', 'DE_AT_LU'), 'DE', zone) AS zone, resolution,
       min(timestamp_utc) AS first_interval, max(timestamp_utc) AS last_interval, count(*) AS n_rows
FROM swissenergy.entsoe_prices WHERE "sequence" = 1 GROUP BY 1, 2, 3
UNION ALL
SELECT 'load', zone, resolution, min(timestamp_utc), max(timestamp_utc), count(*)
FROM swissenergy.entsoe_load GROUP BY 1, 2, 3
UNION ALL
SELECT 'generation', zone, resolution, min(timestamp_utc), max(timestamp_utc), count(*)
FROM swissenergy.entsoe_generation GROUP BY 1, 2, 3
ORDER BY 1, 2, 4
"""

OVERLAP_SQL = """
WITH h AS (
    SELECT IF(zone IN ('DE_LU', 'DE_AT_LU'), 'DE', zone) AS zone,
           date_trunc('hour', timestamp_utc) AS hour_utc, resolution,
           sum(price_eur_mwh * duration_minutes) / sum(duration_minutes) AS price,
           sum(duration_minutes) AS minutes
    FROM swissenergy.entsoe_prices
    WHERE "sequence" = 1 AND price_eur_mwh IS NOT NULL AND NOT qc_flag_range
    GROUP BY 1, 2, 3
)
SELECT a.zone, count(*) AS overlap_hours,
       min(a.hour_utc) AS first_overlap, max(a.hour_utc) AS last_overlap,
       avg(abs(a.price - b.price)) AS mean_abs_diff, max(abs(a.price - b.price)) AS max_abs_diff,
       avg(b.minutes) AS mean_quarter_minutes
FROM h a JOIN h b ON a.zone = b.zone AND a.hour_utc = b.hour_utc
WHERE a.resolution = 'PT60M' AND b.resolution = 'PT15M'
GROUP BY 1 ORDER BY 1
"""

DRIFT_SQL = """
WITH naive AS (
    SELECT IF(zone IN ('DE_LU', 'DE_AT_LU'), 'DE', zone) AS market,
           CAST(date_trunc('week', timestamp_utc) AS date) AS week_start,
           avg(price_eur_mwh) AS naive_row_mean,
           count(*) AS n_rows,
           count_if(resolution = 'PT15M') AS n_quarter_rows
    FROM swissenergy.entsoe_prices
    WHERE "sequence" = 1 AND price_eur_mwh IS NOT NULL AND NOT qc_flag_range
      AND zone IN ('CH', 'DE_LU', 'FR')
      AND timestamp_utc >= TIMESTAMP '2025-08-01 00:00:00'
    GROUP BY 1, 2
)
SELECT n.market, n.week_start, n.naive_row_mean, n.n_rows, n.n_quarter_rows,
       CASE n.market WHEN 'CH' THEN m.price_ch_eur_mwh WHEN 'DE' THEN m.price_de_eur_mwh
                     ELSE m.price_fr_eur_mwh END AS gold_price,
       m.ch_price_hours, w.is_complete
FROM naive n
JOIN swissenergy.gold_market_weekly m ON m.week_start = n.week_start
JOIN swissenergy.gold_dim_week w ON w.week_start = n.week_start
ORDER BY 1, 2
"""


def drift_table(drift: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for market, date in SWITCHES.items():
        sw = pd.Timestamp(date)
        d = drift[(drift["market"] == market) & drift["is_complete"]
                  & (drift["week_start"] >= sw - np.timedelta64(56, "D"))
                  & (drift["week_start"] < sw + np.timedelta64(56, "D"))].copy()
        d["period"] = (d["week_start"] + np.timedelta64(6, "D") < sw).map({True: "before", False: "after"})
        d["drift"] = d["naive_row_mean"] - d["gold_price"]
        for period, g in d.groupby("period"):
            rows.append({"market": market, "switch": date, "period": period, "weeks": len(g),
                         "mean_abs_drift": g["drift"].abs().mean(), "max_abs_drift": g["drift"].abs().max(),
                         "mean_rows_per_week": g["n_rows"].mean()})
    return pd.DataFrame(rows)


def cloudwatch(start: datetime, end: datetime) -> pd.DataFrame:
    cw = boto3.client("cloudwatch", region_name="us-east-1")
    rows = []
    for fn in FUNCTIONS:
        for metric in ("Invocations", "Errors"):
            pts = cw.get_metric_statistics(
                Namespace="AWS/Lambda", MetricName=metric, Dimensions=[{"Name": "FunctionName", "Value": fn}],
                StartTime=start, EndTime=end, Period=86400, Statistics=["Sum"])["Datapoints"]
            for p in pts:
                rows.append({"function": fn, "metric": metric, "day": p["Timestamp"].date(), "sum": p["Sum"]})
    return pd.DataFrame(rows)


def results_md(timeline, overlap, drift_sum, drift, cw, cw_window) -> str:
    L = ["# RQ5: switch from 60- to 15-minute products", "",
         "Generated by `analysis/rq5_resolution_switch.py` (read-only: Silver, Gold, CloudWatch).", "",
         "## 1. Resolution timeline (Silver)", "",
         "| Dataset | Zone | Resolution | First interval | Last interval | Rows |", "|---|---|---|---|---|---:|"]
    for r in timeline.itertuples():
        L.append(f"| {r.dataset} | {r.zone} | {r.resolution} | {pd.Timestamp(r.first_interval):%Y-%m-%d %H:%M} | "
                 f"{pd.Timestamp(r.last_interval):%Y-%m-%d %H:%M} | {r.n_rows:,} |")
    L += ["", "## 2. Hours published in both resolutions (prices)", ""]
    if len(overlap):
        L += ["| Zone | Overlap hours | First | Last | Mean abs. difference hourly vs. mean of quarters "
              "(EUR/MWh) | Max abs. difference |", "|---|---:|---|---|---:|---:|"]
        for r in overlap.itertuples():
            L.append(f"| {r.zone} | {r.overlap_hours:,} | {pd.Timestamp(r.first_overlap):%Y-%m-%d} | "
                     f"{pd.Timestamp(r.last_overlap):%Y-%m-%d} | {r.mean_abs_diff:.2f} | {r.max_abs_diff:.2f} |")
        L += ["", "Gold uses the finest resolution where both exist, so these hours are counted once."]
    else:
        L += ["No hour exists in both resolutions."]
    L += ["", "## 3. Aggregate drift: naive row mean vs. Gold (duration-weighted)", "",
          "Weekly price, 8 complete weeks before and after each switch. Drift = naive average over all "
          "rows minus the Gold value. Before a switch both are identical by construction; after it, "
          "the naive mean weights each 15-minute row like an hour.", "",
          "| Market | Switch | Period | Weeks | Rows per week | Mean abs. drift (EUR/MWh) | Max abs. drift |",
          "|---|---|---|---:|---:|---:|---:|"]
    for r in drift_sum.sort_values(["switch", "market", "period"], ascending=[True, True, False]).itertuples():
        L.append(f"| {r.market} | {r.switch} | {r.period} | {r.weeks} | {r.mean_rows_per_week:.0f} | "
                 f"{r.mean_abs_drift:.2f} | {r.max_abs_drift:.2f} |")
    ch = drift[(drift["market"] == "CH") & drift["is_complete"] & (drift["week_start"] >= "2026-09-01")]
    L += ["", "## 4. Gold coverage (CH)", "",
          f"Complete weeks since 2026-09-01: {len(ch)}; weeks with exactly 168 CH price hours: "
          f"{(ch['ch_price_hours'] == 168).sum()} (Gold build check, runs after every Silver run).", ""]
    L += ["## 5. Lambda runs around the CH switch", "",
          f"CloudWatch, daily sums {cw_window[0]:%Y-%m-%d} .. {cw_window[1]:%Y-%m-%d}."]
    if len(cw):
        s = cw.pivot_table(index="function", columns="metric", values="sum", aggfunc="sum").fillna(0)
        err_days = cw[(cw["metric"] == "Errors") & (cw["sum"] > 0)].sort_values(["function", "day"])
        L += ["", "| Function | Invocations | Errors |", "|---|---:|---:|"]
        for fn, r in s.iterrows():
            L.append(f"| {fn} | {int(r.get('Invocations', 0))} | {int(r.get('Errors', 0))} |")
        L += ["", "Days with errors: " + (", ".join(f"{r.function} {r.day} ({int(r.sum)})"
                                                    for r in err_days.itertuples()) or "none")]
    else:
        L += ["", "No CloudWatch data returned (metrics are kept 15 months; check permissions)."]
    L += ["", "## 6. Code adaptations (from the repository)", "",
          "| Layer | Change | Where |", "|---|---|---|",
          "| Silver | Resolution read per `Period` and stored per row (`resolution`, `duration_minutes`); "
          "no resampling | `transformations/silver_entsoe.py` (`_resolution`, `parse_entsoe`) |",
          "| Silver | Natural key includes `resolution`, so PT60M and PT15M rows of the same hour coexist "
          "instead of overwriting each other | `silver_entsoe.DATASETS[*]['key']` |",
          "| Silver | QC series grouped by resolution; step/persistence checks never cross a resolution "
          "change or a time gap | `qc_engine._contiguous`, `DATASETS[*]['group']` |",
          "| Gold | Duration-weighted means, MWh = MW x minutes / 60; finest resolution wins per hour "
          "| `transformations/silver_to_gold.sql` (`price_hour`, `load_hour`, `gen_hour`) |",
          "| Gold | Build check: every complete week has 168 CH price hours | `silver_to_gold.CHECKS` |",
          "| Ops | ENTSO-E ingestion moved to 15:00 UTC, Silver to 15:30 UTC (CH/IT results publish later) "
          "| `scripts/deploy_lambdas.py` (commit 21c4d13) |", ""]
    return "\n".join(L)


def main() -> int:
    timeline = read_sql(TIMELINE_SQL)
    overlap = read_sql(OVERLAP_SQL)
    drift = read_sql(DRIFT_SQL)
    drift_sum = drift_table(drift)
    window = (datetime(2026, 10, 20, tzinfo=timezone.utc), datetime.now(timezone.utc) - timedelta(hours=1))
    try:
        cw = cloudwatch(*window)
    except Exception as err:  # noqa: BLE001 (report, do not fail the analysis)
        print(f"CloudWatch not available: {err}")
        cw = pd.DataFrame()
    text = results_md(timeline, overlap, drift_sum, drift, cw, window)
    RESULTS_MD.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
