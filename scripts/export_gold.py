"""Export Gold tables, views and model results as CSV for the dashboard (Power BI).

Writes to ``exports/`` (git-ignored). Rerun before a presentation to refresh
the dashboard: in Power BI, Home -> Refresh reloads the CSV files in place.

Files
    weekly_wide.csv         v_weekly_wide: one row per complete week since 2015,
                            prices, premium, load, generation, gas and all
                            regional hydro columns (RQ1 input)
    hydro_weekly.csv        gold_hydro_weekly since 2000: one row per week and
                            region (long format, best for region slicers)
    dim_week.csv            gold_dim_week since 2000 (calendar dimension)
    rq1_effects.csv         RQ1 winter/summer effects per driver and robustness
                            specification (EUR/MWh per unit and per SD, CI)
    rq2_predictions.csv     RQ2 test-period forecasts per model, region, horizon
    rq2_scores.csv          RQ2 MAE/RMSE per model, region, horizon, training window
    pipeline_status.csv     per Silver/Gold table: rows, first/last date,
                            QC-flagged rows (the "data lake" page)

Relationships for the Power BI model: ``week_start`` links weekly_wide,
hydro_weekly and dim_week; rq2_predictions links through ``target_week``.

Credentials: default boto3 chain (``aws sso login``).

Usage:
    python scripts/export_gold.py              # everything
    python scripts/export_gold.py --no-models  # data only (fast, no RQ1/RQ2 refit)
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from athena_io import read_sql  # noqa: E402

OUT = ROOT / "exports"

DATA = {
    "weekly_wide": "SELECT * FROM swissenergy.v_weekly_wide ORDER BY week_start",
    "hydro_weekly": "SELECT * FROM swissenergy.gold_hydro_weekly "
                    "WHERE week_start >= DATE '2000-01-03' ORDER BY week_start, region",
    "dim_week": "SELECT * FROM swissenergy.gold_dim_week "
                "WHERE week_start >= DATE '2000-01-03' ORDER BY week_start",
}

# table -> (time column, partitioned by year?)
STATUS_TABLES = {
    "entsoe_prices": "timestamp_utc", "entsoe_load": "timestamp_utc",
    "entsoe_generation": "timestamp_utc", "meteoswiss_daily": "date",
    "slf_snow_daily": "date", "sfoe_reservoirs": "week_date", "worldbank_commodities": "month",
}
GOLD_TABLES = ["gold_market_weekly", "gold_hydro_weekly", "gold_dim_week"]


def pipeline_status() -> pd.DataFrame:
    parts = [f"SELECT '{t}' AS table_name, 'silver' AS layer, count(*) AS rows, "
             f"CAST(min({c}) AS varchar) AS first_date, CAST(max({c}) AS varchar) AS last_date, "
             f"count_if(qc_flag_any) AS qc_flagged_rows FROM swissenergy.{t}"
             for t, c in STATUS_TABLES.items()]
    parts += [f"SELECT '{t}', 'gold', count(*), CAST(min(week_start) AS varchar), "
              f"CAST(max(week_start) AS varchar), CAST(NULL AS bigint) FROM swissenergy.{t}"
              for t in GOLD_TABLES]
    df = read_sql(" UNION ALL ".join(parts))
    df["qc_flagged_pct"] = (df["qc_flagged_rows"] / df["rows"] * 100).round(2)
    df["exported_at_utc"] = pd.Timestamp.now(tz="UTC").strftime("%Y-%m-%d %H:%M")
    return df


def rq1_effects() -> pd.DataFrame:
    import rq1_robustness_and_charts as rq1r
    rows = []
    for spec, res in rq1r.robustness(rq1r.rq1.load()).items():
        for (driver, season), e in res["effects"].items():
            rows.append({"specification": spec, "driver": rq1r.LABELS[driver], "season": season,
                         "effect_per_unit": e["effect"], "effect_per_sd": e["std_effect"],
                         "ci_low_per_sd": e["std_effect"] - 1.96 * e["std_se"],
                         "ci_high_per_sd": e["std_effect"] + 1.96 * e["std_se"],
                         "p_value": e["p"], "n_weeks": res["n"], "r2": res["r2"]})
    return pd.DataFrame(rows)


def rq2_results() -> tuple[pd.DataFrame, pd.DataFrame]:
    import rq2_reservoir_forecast as rq2
    scores, preds, _ = rq2.run(rq2.load())
    return preds, scores


def write(df: pd.DataFrame, name: str) -> None:
    path = OUT / f"{name}.csv"
    df.to_csv(path, index=False, encoding="utf-8")
    print(f"{path.relative_to(ROOT)}: {len(df)} rows, {df.shape[1]} columns")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-models", action="store_true", help="skip the RQ1/RQ2 refits")
    args = parser.parse_args()
    OUT.mkdir(exist_ok=True)
    for name, sql in DATA.items():
        write(read_sql(sql), name)
    write(pipeline_status(), "pipeline_status")
    if not args.no_models:
        write(rq1_effects(), "rq1_effects")
        preds, scores = rq2_results()
        write(preds, "rq2_predictions")
        write(scores, "rq2_scores")
        import business_questions as bq
        res = bq.run()
        for key, name in (("analogs", "bq2_analog_years"), ("band", "bq3_reservoir_band"),
                          ("lags", "bq4_lag_profile"), ("rolling", "bq5_rolling_effects")):
            write(res[key], name)
    return 0


if __name__ == "__main__":
    sys.exit(main())
