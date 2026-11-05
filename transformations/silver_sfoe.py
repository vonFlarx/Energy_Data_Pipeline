"""Silver: SFOE weekly reservoir storage per region.

Table sfoe_reservoirs, one row per week and region:
    week_date     date as published in column "Datum" (weekly, stock at
                  Sunday 24:00, i.e. the Monday 00:00 this date stands for)
    region        Wallis | Graubuenden | Tessin | UebrigCH | TotalCH
    stored_gwh    energy content of the reservoirs (GWh)
    capacity_gwh  maximum energy content (GWh); changes when dams are raised
    fill_pct      stored_gwh / capacity_gwh * 100
Every Bronze file is a full snapshot since 2000, so Silver is rebuilt from
the newest file on every run (small table, no partitions).
"""

from __future__ import annotations

import io

import pandas as pd

import silver_common as sc
from qc_engine import QCRule, apply_qc_multi

LOG = sc.LOG
TABLE = "sfoe_reservoirs"
REGIONS = ["Wallis", "Graubuenden", "Tessin", "UebrigCH", "TotalCH"]
RULES = {
    "stored_gwh": QCRule(lo=0, min_run=3),            # identical 3 weeks in a row is suspicious
    "fill_pct": QCRule(lo=0, hi=100, max_step=15),    # > 15 pp in one week is implausible
}


def run(rebuild: bool, ingest_dates: set[str], event: dict) -> list[dict]:
    objs = sc.list_raw("raw/sfoe/dataset=reservoir_levels/", ".csv")
    if not objs:
        return [{"table": TABLE, "rows": 0}]
    latest = sc.latest_per(objs, lambda k: "latest")[0]
    raw = pd.read_csv(io.BytesIO(sc.read_bytes(latest["Key"])))
    frames = []
    for region in REGIONS:
        frames.append(pd.DataFrame({
            "week_date": pd.to_datetime(raw["Datum"]),
            "region": region,
            "stored_gwh": pd.to_numeric(raw[f"{region}_speicherinhalt_gwh"], errors="coerce"),
            "capacity_gwh": pd.to_numeric(raw[f"{region}_max_speicherinhalt_gwh"], errors="coerce"),
        }))
    df = pd.concat(frames, ignore_index=True)
    df["fill_pct"] = (df["stored_gwh"] / df["capacity_gwh"] * 100).round(2)
    df["duration_minutes"] = 7 * 1440
    df["ingested_at"] = pd.to_datetime(latest["LastModified"], utc=True)
    df["source_key"] = latest["Key"]
    df = apply_qc_multi(df.sort_values(["region", "week_date"]).reset_index(drop=True),
                        RULES, ["region"], "week_date")
    sc.write_table(df, TABLE, "overwrite",
                   "Silver SFOE weekly reservoir storage per region since 2000, QC-flagged",
                   dtype={"week_date": "date"})
    return [{"table": TABLE, "rows": len(df), "last_week": str(df["week_date"].max().date()),
             "qc_flagged": int(df["qc_flag_any"].sum()), "source_key": latest["Key"]}]
