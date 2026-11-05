"""Silver: MeteoSwiss daily station data.

Tables:
    meteoswiss_daily     one row per collection, station and day (UTC day),
                         partitioned by year, from 1991 (start of the WMO
                         1991-2020 climate normal used for anomalies; Bronze
                         keeps the full record)
    meteoswiss_stations  station metadata + SFOE reservoir region

Selected parameters (MeteoSwiss short name -> column):
    tre200d0  temp_mean_c           air temperature 2 m, daily mean (°C)
    tre200dx  temp_max_c            daily maximum (°C)
    tre200dn  temp_min_c            daily minimum (°C)
    rka150d0  precip_mm             precipitation, daily total 0-0 UTC (mm)
    rre150d0  precip_6to6_mm        precipitation, 6 UTC - 6 UTC next day (mm)
    htoautd0  snow_depth_cm         snow depth, automatic, 6 UTC (cm)
    gre000d0  global_radiation_wm2  global radiation, daily mean (W/m²)
    sre000d0  sunshine_min          sunshine duration, daily total (min)
    ure200d0  rel_humidity_pct      relative humidity 2 m, daily mean (%)
Precipitation stations (ogd-smn-precip) only measure the two precipitation
columns; the others stay empty for them.

Bronze holds full snapshots per station: "historical" (start .. Dec 31 of
last year) and "recent" (Jan 1 of this year .. yesterday), fetched daily.
Rebuild uses the newest file of each kind per station; incremental runs use
the files ingested on the given days. Latest ingestion wins per key.
"""

from __future__ import annotations

import io
from concurrent.futures import ThreadPoolExecutor

import pandas as pd

import silver_common as sc
from qc_engine import QCRule, apply_qc_multi

LOG = sc.LOG
MIN_DATE = pd.Timestamp("1991-01-01")
PARAMS = {
    "tre200d0": "temp_mean_c", "tre200dx": "temp_max_c", "tre200dn": "temp_min_c",
    "rka150d0": "precip_mm", "rre150d0": "precip_6to6_mm", "htoautd0": "snow_depth_cm",
    "gre000d0": "global_radiation_wm2", "sre000d0": "sunshine_min", "ure200d0": "rel_humidity_pct",
}
VALUE_COLS = list(PARAMS.values())
RULES = {
    "temp_mean_c": QCRule(lo=-40, hi=35, max_step=15, min_run=5),
    "temp_max_c": QCRule(lo=-40, hi=42, max_step=20),
    "temp_min_c": QCRule(lo=-45, hi=32, max_step=20),
    "precip_mm": QCRule(lo=0, hi=300, min_run=5, persistence_ignore=0),
    "precip_6to6_mm": QCRule(lo=0, hi=300, min_run=5, persistence_ignore=0),
    "snow_depth_cm": QCRule(lo=0, hi=800, max_step=150, min_run=30, persistence_ignore=0),
    "global_radiation_wm2": QCRule(lo=0, hi=400, min_run=5),
    "sunshine_min": QCRule(lo=0, hi=960),
    "rel_humidity_pct": QCRule(lo=0, hi=100, min_run=5),
}
KEY = ["collection", "station_abbr", "date"]
TABLE = "meteoswiss_daily"
REBUILD_BATCH_STATIONS = 40  # stations per batch on rebuild (Lambda memory limit 3 GB)


def parse_station(obj: dict) -> pd.DataFrame:
    key = obj["Key"]
    wanted = {"station_abbr", "reference_timestamp", *PARAMS}
    df = pd.read_csv(io.BytesIO(sc.read_bytes(key)), sep=";", encoding="latin-1",
                     usecols=lambda c: c in wanted)
    df["date"] = pd.to_datetime(df.pop("reference_timestamp"), format="%d.%m.%Y %H:%M")
    df = df[df["date"] >= MIN_DATE].rename(columns=PARAMS)
    for col in VALUE_COLS:
        df[col] = pd.to_numeric(df[col], errors="coerce") if col in df else float("nan")
    df["collection"] = sc.partition_value(key, "collection")
    df["duration_minutes"] = 1440
    df["ingested_at"] = obj["LastModified"]
    df["source_key"] = key
    return df[["collection", "station_abbr", "date", *VALUE_COLS,
               "duration_minutes", "ingested_at", "source_key"]]


def select_files(rebuild: bool, ingest_dates: set[str]) -> list[dict]:
    objs = [o for o in sc.list_raw("raw/meteoswiss/", ".csv", None if rebuild else ingest_dates)
            if "/granularity=d/" in o["Key"]]
    if not rebuild:
        # Incremental runs only take the small "recent" files. "historical" files
        # (decades per station) arrive once a year and are picked up by the yearly
        # rebuild scheduled right after the yearly historical fetch.
        return [o for o in objs if "/kind=recent/" in o["Key"]]
    if rebuild:  # newest snapshot per collection, kind and station
        objs = sc.latest_per(objs, lambda k: (sc.partition_value(k, "collection"),
                                              sc.partition_value(k, "kind"),
                                              k.rsplit("/", 1)[1].split("_")[0]))
    return objs


def build_daily(rebuild: bool, ingest_dates: set[str]) -> dict:
    """Incremental runs process all new files at once (small). A rebuild covers
    ~300 stations x 35 years and does not fit into Lambda memory in one go, so
    it runs in batches of whole stations: stations are independent (dedup key
    and QC series are per station), the first batch overwrites, later append."""
    objs = select_files(rebuild, ingest_dates)
    LOG.info("meteoswiss: %d raw station files", len(objs))
    station = lambda o: (sc.partition_value(o["Key"], "collection"),
                         o["Key"].rsplit("/", 1)[1].split("_")[0])
    if rebuild:
        by_station: dict = {}
        for o in objs:
            by_station.setdefault(station(o), []).append(o)
        groups = list(by_station.values())
        batches = [[o for g in groups[i:i + REBUILD_BATCH_STATIONS] for o in g]
                   for i in range(0, len(groups), REBUILD_BATCH_STATIONS)]
    else:
        batches = [objs]

    total, flagged, failed, written = 0, 0, 0, False
    for n, batch in enumerate(batches, 1):
        frames = []
        with ThreadPoolExecutor(max_workers=16) as pool:
            for res in pool.map(_safe_parse, batch):
                if res is None:
                    failed += 1
                elif not res.empty:
                    frames.append(res)
        if not frames:
            continue
        result = sc.merge_by_year(
            pd.concat(frames, ignore_index=True), TABLE, KEY, "date",
            finalize=lambda df: apply_qc_multi(df, RULES, ["collection", "station_abbr"], "date"),
            description="Silver MeteoSwiss daily station values since 1991 (UTC days), QC-flagged",
            rebuild=rebuild, dtype={"date": "date"},
            write_mode=("append" if written else "overwrite") if rebuild else None)
        written = True
        total += result["rows"]
        flagged += result.get("qc_flagged") or 0
        LOG.info("meteoswiss batch %d/%d: %d rows", n, len(batches), result["rows"])
    return {"table": TABLE, "rows": total, "qc_flagged": flagged, "batches": len(batches),
            "raw_files": len(objs), "failed_files": failed}


def _safe_parse(obj: dict) -> pd.DataFrame | None:
    try:
        return parse_station(obj)
    except Exception:
        LOG.exception("Could not parse %s; skipped", obj["Key"])
        return None


def build_stations() -> dict:
    metas = [o for o in sc.list_raw("raw/meteoswiss/", ".csv") if "/kind=meta/" in o["Key"]
             and "meta_stations" in o["Key"]]
    frames = []
    for o in sc.latest_per(metas, lambda k: sc.partition_value(k, "collection")):
        df = pd.read_csv(io.BytesIO(sc.read_bytes(o["Key"])), sep=";", encoding="cp1252")
        df["collection"] = sc.partition_value(o["Key"], "collection")
        frames.append(df)
    st = pd.concat(frames, ignore_index=True)
    out = pd.DataFrame({
        "collection": st["collection"], "station_abbr": st["station_abbr"],
        "station_name": st["station_name"], "canton": st["station_canton"],
        "sfoe_region": st["station_canton"].map(sc.sfoe_region),
        "height_masl": pd.to_numeric(st["station_height_masl"], errors="coerce"),
        "lat": pd.to_numeric(st["station_coordinates_wgs84_lat"], errors="coerce"),
        "lon": pd.to_numeric(st["station_coordinates_wgs84_lon"], errors="coerce"),
        "data_since": pd.to_datetime(st["station_data_since"], format="%d.%m.%Y", errors="coerce"),
        "station_type": st.get("station_type_en"),
    })
    sc.write_table(out, "meteoswiss_stations", "overwrite",
                   "MeteoSwiss stations with canton -> SFOE reservoir region mapping",
                   dtype={"data_since": "date"})
    return {"table": "meteoswiss_stations", "rows": len(out)}


def run(rebuild: bool, ingest_dates: set[str], event: dict) -> list[dict]:
    return [build_stations(), build_daily(rebuild, ingest_dates)]
