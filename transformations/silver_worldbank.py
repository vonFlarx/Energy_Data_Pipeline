"""Silver: World Bank Pink Sheet monthly commodity prices.

Table worldbank_commodities, one row per month and commodity:
    month      first day of the month
    commodity  e.g. "Natural gas, Europe" (TTF), "Natural gas, US", "Coal, Australian"
    unit       e.g. "$/mmbtu", "$/mt", "$/bbl"
    price      nominal US dollars in ``unit``
The XLSX ("Monthly Prices" sheet) is a full snapshot since 1960, so Silver
is rebuilt from the newest Bronze file on every run. Cells marked "…" before
a commodity's first value mean the series had not started yet; they are not
observations and produce no row. Later "…" cells are kept as missing values
(qc_flag_missing).
"""

from __future__ import annotations

import io
import re

import pandas as pd

import silver_common as sc
from qc_engine import QCRule, apply_qc

LOG = sc.LOG
TABLE = "worldbank_commodities"
SHEET = "Monthly Prices"


def parse(body: bytes) -> pd.DataFrame:
    raw = pd.read_excel(io.BytesIO(body), sheet_name=SHEET, header=None)
    header_row = next(i for i in range(15) if str(raw.iloc[i, 1]).strip().lower().startswith("crude oil"))
    names, units = raw.iloc[header_row], raw.iloc[header_row + 1]
    data = raw.iloc[header_row + 2:]
    data = data[data[0].astype(str).str.match(r"^\d{4}M\d{2}$")]
    months = pd.to_datetime(data[0].astype(str).str.replace("M", "-") + "-01")
    frames = []
    for col in raw.columns[1:]:
        name = names[col]
        if not isinstance(name, str) or not name.strip():
            continue
        values = pd.to_numeric(data[col], errors="coerce")
        first = values.first_valid_index()
        if first is None:
            continue
        keep = data.index >= first
        frames.append(pd.DataFrame({
            "month": months[keep].values,
            "commodity": re.sub(r"\s*\*+$", "", name.strip()),
            "unit": str(units[col]).strip().strip("()") if isinstance(units[col], str) else "",
            "price": values[keep].values,
        }))
    return pd.concat(frames, ignore_index=True)


def run(rebuild: bool, ingest_dates: set[str], event: dict) -> list[dict]:
    objs = sc.list_raw("raw/worldbank/dataset=pink_sheet_monthly/", ".xlsx")
    if not objs:
        return [{"table": TABLE, "rows": 0}]
    latest = sc.latest_per(objs, lambda k: "latest")[0]
    df = parse(sc.read_bytes(latest["Key"]))
    df["resolution"] = "P1M"
    df["ingested_at"] = pd.to_datetime(latest["LastModified"], utc=True)
    df["source_key"] = latest["Key"]
    # Prices of these commodities cannot be negative; no step check: 2022 gas spikes are real.
    df = apply_qc(df, "price", QCRule(lo=0), ["commodity"], time_col="month")
    sc.write_table(df, TABLE, "overwrite",
                   "Silver World Bank Pink Sheet monthly commodity prices (nominal USD)",
                   dtype={"month": "date"})
    return [{"table": TABLE, "rows": len(df), "commodities": int(df["commodity"].nunique()),
             "last_month": str(df["month"].max().date()), "qc_flagged": int(df["qc_flag_any"].sum()),
             "source_key": latest["Key"]}]
