"""Silver: SLF daily snow data (IMIS automatic stations + manual study plots).

Tables:
    slf_snow_daily  one row per network, station and day (UTC date of the
                    measurement), partitioned by year, from 1991:
                    hs_cm (snow depth), hn_1d_cm (24 h new snow),
                    hnw_1d_mm (water equivalent of new snow; study plots only),
                    measure_time_utc (00:00 for IMIS, 06:00 for study plots)
    slf_stations    station metadata (canton from the SLF API) + SFOE region

Bronze sources:
    historical  full-history CSV files (daily_snow.csv, all-stations.csv)
    recent      daily API JSON with the last 7 days (overlapping on purpose)
Rebuild: newest historical file per dataset + all recent JSON files.
Incremental: recent files ingested on the given days. Latest ingestion wins.
"""

from __future__ import annotations

import io
import json

import pandas as pd

import silver_common as sc
from qc_engine import QCRule, apply_qc_multi

LOG = sc.LOG
MIN_DATE = pd.Timestamp("1991-01-01")
NETWORK = {"imis_daily_snow": "IMIS", "studyplot_measurements": "STUDYPLOT"}
RULES = {
    "hs_cm": QCRule(lo=0, hi=1000, max_step=150, min_run=21, persistence_ignore=0),
    "hn_1d_cm": QCRule(lo=0, hi=250),
    "hnw_1d_mm": QCRule(lo=0, hi=300),
}
KEY = ["network", "station_code", "date"]
TABLE = "slf_snow_daily"


def to_frame(records: pd.DataFrame, network: str, obj: dict) -> pd.DataFrame:
    df = pd.DataFrame({
        "network": network,
        "station_code": records["station_code"],
        "measure_time_utc": pd.to_datetime(records["measure_date"], utc=True, format="mixed"),
        "hs_cm": pd.to_numeric(records.get("HS"), errors="coerce"),
        "hn_1d_cm": pd.to_numeric(records.get("HN_1D"), errors="coerce"),
        "hnw_1d_mm": pd.to_numeric(records["HNW_1D"], errors="coerce") if "HNW_1D" in records else float("nan"),
    })
    df["date"] = df["measure_time_utc"].dt.tz_convert("UTC").dt.tz_localize(None).dt.normalize()
    df = df[df["date"] >= MIN_DATE]
    df["duration_minutes"] = 1440
    df["ingested_at"] = obj["LastModified"]
    df["source_key"] = obj["Key"]
    return df


def parse(obj: dict) -> pd.DataFrame:
    key = obj["Key"]
    network = NETWORK[sc.partition_value(key, "dataset")]
    body = sc.read_bytes(key)
    if key.endswith(".json"):
        records = pd.DataFrame(json.loads(body))
        if records.empty:
            return pd.DataFrame()
    else:
        cols = {"station_code", "measure_date", "HS", "HN_1D", "HNW_1D"}
        records = pd.read_csv(io.BytesIO(body), usecols=lambda c: c in cols)
    return to_frame(records, network, obj)


def build_daily(rebuild: bool, ingest_dates: set[str]) -> dict:
    objs = []
    for dataset in NETWORK:
        prefix = f"raw/slf/dataset={dataset}/"
        if rebuild:
            hist = sc.list_raw(prefix + "kind=historical/", ".csv")
            objs += sc.latest_per(hist, lambda k: "hist")
            objs += sc.list_raw(prefix + "kind=recent/", ".json")
        else:
            objs += sc.list_raw(prefix + "kind=recent/", ".json", ingest_dates)
    LOG.info("slf: %d raw files", len(objs))
    frames = []
    for o in objs:
        try:
            frames.append(parse(o))
        except Exception:
            LOG.exception("Could not parse %s; skipped", o["Key"])
    frames = [f for f in frames if not f.empty]
    if not frames:
        return {"table": TABLE, "rows": 0, "raw_files": len(objs)}
    new = pd.concat(frames, ignore_index=True)
    result = sc.merge_by_year(
        new, TABLE, KEY, "date",
        finalize=lambda df: apply_qc_multi(df, RULES, ["network", "station_code"], "date"),
        description="Silver SLF daily snow (IMIS + study plots) since 1991, QC-flagged",
        rebuild=rebuild, dtype={"date": "date"}, timestamp_cols=("measure_time_utc",))
    return {**result, "raw_files": len(objs)}


def build_stations() -> dict:
    frames = []
    for dataset, network in (("imis_stations", "IMIS"), ("studyplot_stations", "STUDYPLOT")):
        objs = sc.list_raw(f"raw/slf/dataset={dataset}/kind=recent/", ".json")
        if not objs:
            continue
        latest = sc.latest_per(objs, lambda k: "latest")[0]
        df = pd.DataFrame(json.loads(sc.read_bytes(latest["Key"])))
        df["network"] = network
        frames.append(df)
    st = pd.concat(frames, ignore_index=True)
    out = pd.DataFrame({
        "network": st["network"], "station_code": st["code"], "station_name": st["label"],
        "canton": st.get("canton_code"), "country": st.get("country_code"),
        "sfoe_region": st.get("canton_code").map(sc.sfoe_region),
        "elevation_masl": pd.to_numeric(st["elevation"], errors="coerce"),
        "lat": pd.to_numeric(st["lat"], errors="coerce"),
        "lon": pd.to_numeric(st["lon"], errors="coerce"),
        "station_type": st.get("type"),
    })
    sc.write_table(out, "slf_stations", "overwrite",
                   "SLF stations (IMIS + study plots) with canton -> SFOE reservoir region")
    return {"table": "slf_stations", "rows": len(out)}


def run(rebuild: bool, ingest_dates: set[str], event: dict) -> list[dict]:
    return [build_stations(), build_daily(rebuild, ingest_dates)]
