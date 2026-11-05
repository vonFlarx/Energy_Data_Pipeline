"""Bronze -> Silver transformation Lambda (Task 2.2, RQ5). Starts with ENTSO-E.

Reads raw ENTSO-E XML from ``raw/entsoe/``, parses it into tidy rows and
writes partitioned Parquet to ``clean/`` while registering the tables in
the Glue catalog (database ``swissenergy``) so Athena can query them
immediately. Runs on the AWS SDK for pandas Lambda layer.

Silver tables (one row per interval, UTC, never resampled):
    entsoe_prices      timestamp_utc, zone, sequence, price_eur_mwh, ...
    entsoe_load        timestamp_utc, zone, load_mw, ...
    entsoe_generation  timestamp_utc, zone, psr_type, psr_name, direction, generation_mw, ...
Common columns: resolution (PT15M/PT60M), duration_minutes, curve_type,
ingested_at, source_key, qc_flag_* (see qc_engine.py); partitioned by year.

Rules applied:
* UTC everywhere; ``duration_minutes`` from each period's own resolution, so
  the Nov 2026 switch to 15-minute products needs no special handling.
* Compressed curves (curveType A03): omitted positions repeat the previous
  value, so they are forward-filled; genuine gaps (A01) stay missing.
* Overlapping ingestions are deduplicated on the natural key, latest wins.
* DE_LU publishes two parallel price series since 2025 (classification
  sequence 1 and 2); both are kept, distinguished by ``sequence``.

Event (all optional):
    {"mode": "incremental", "ingest_dates": ["2026-11-05"], "datasets": ["prices"]}
    {"mode": "rebuild"}   # reprocess every raw file (after parser changes)
Incremental default: raw files ingested today or yesterday (UTC).
"""

from __future__ import annotations

import logging
import os
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import awswrangler as wr
import boto3
import pandas as pd

from qc_engine import QCRule, apply_qc

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

BUCKET = os.environ.get("BUCKET", "swissenergy-dl-353400075932")
DATABASE = os.environ.get("GLUE_DATABASE", "swissenergy")
S3 = boto3.client("s3")

PSR_NAMES = {
    "B01": "Biomass", "B02": "Fossil Brown coal/Lignite", "B03": "Fossil Coal-derived gas",
    "B04": "Fossil Gas", "B05": "Fossil Hard coal", "B06": "Fossil Oil", "B07": "Fossil Oil shale",
    "B08": "Fossil Peat", "B09": "Geothermal", "B10": "Hydro Pumped Storage",
    "B11": "Hydro Run-of-river and poundage", "B12": "Hydro Water Reservoir", "B13": "Marine",
    "B14": "Nuclear", "B15": "Other renewable", "B16": "Solar", "B17": "Waste",
    "B18": "Wind Offshore", "B19": "Wind Onshore", "B20": "Other", "B25": "Energy storage",
}

# dataset -> natural key (dedup), value column, QC thresholds
DATASETS = {
    "prices": {
        "key": ["timestamp_utc", "zone", "sequence", "resolution"],
        "value": "price_eur_mwh",
        # SDAC harmonised limits: -500 .. +4000 EUR/MWh (before 2022: +3000)
        "qc": QCRule(lo=-500, hi=4000, max_step=1000, min_run=24),
        "group": ["zone", "sequence", "resolution"],
    },
    "load": {
        "key": ["timestamp_utc", "zone", "resolution"],
        "value": "load_mw",
        "qc": QCRule(lo=2000, hi=15000, max_step=2500, min_run=8),  # Swiss load ~4-11 GW
        "group": ["zone", "resolution"],
    },
    "generation": {
        "key": ["timestamp_utc", "zone", "psr_type", "direction", "resolution"],
        "value": "generation_mw",
        "qc": QCRule(lo=0, hi=12000, min_run=48),  # no step check: hydro ramps legitimately
        "group": ["zone", "psr_type", "direction", "resolution"],
    },
}


# --------------------------------------------------------------------------
# XML parsing
# --------------------------------------------------------------------------
def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(elem, name):
    for c in elem:
        if _local(c.tag) == name:
            return c
    return None


def _text(elem, *path):
    node = elem
    for name in path:
        node = _child(node, name) if node is not None else None
    return node.text.strip() if node is not None and node.text else None


def _resolution(text: str) -> int:
    """ISO 8601 duration -> minutes (PT15M, PT30M, PT60M, PT1H, P1D)."""
    if text.startswith("PT") and text.endswith("M"):
        return int(text[2:-1])
    if text.startswith("PT") and text.endswith("H"):
        return int(text[2:-1]) * 60
    if text == "P1D":
        return 1440
    raise ValueError(f"unsupported resolution {text}")


def _time(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc)


def parse_entsoe(xml_bytes: bytes, dataset: str, zone: str) -> list[dict]:
    root = ET.fromstring(xml_bytes)
    if "Acknowledgement" in _local(root.tag):
        return []
    rows = []
    for ts in (e for e in root if _local(e.tag) == "TimeSeries"):
        curve = _text(ts, "curveType") or "A01"
        base = {"zone": zone, "curve_type": curve}
        if dataset == "prices":
            base["sequence"] = int(_text(ts, "classificationSequence_AttributeInstanceComponent.position") or 1)
            base["currency"] = _text(ts, "currency_Unit.name") or ""
        elif dataset == "generation":
            psr = _text(ts, "MktPSRType", "psrType") or ""
            base["psr_type"] = psr
            base["psr_name"] = PSR_NAMES.get(psr, psr)
            # Pumping (consumption) is reported with an out-of-zone domain.
            base["direction"] = "consumption" if _child(ts, "outBiddingZone_Domain.mRID") is not None else "generation"
        for period in (e for e in ts if _local(e.tag) == "Period"):
            start = _time(_text(period, "timeInterval", "start"))
            end = _time(_text(period, "timeInterval", "end"))
            res_text = _text(period, "resolution")
            minutes = _resolution(res_text)
            step = timedelta(minutes=minutes)
            values = {}
            for point in (e for e in period if _local(e.tag) == "Point"):
                pos = int(_text(point, "position"))
                val = _text(point, "price.amount") or _text(point, "quantity")
                values[pos] = float(val) if val is not None else None
            last = None
            for pos in range(1, int((end - start) / step) + 1):
                if pos in values:
                    last = values[pos]
                elif curve != "A03" or last is None:
                    continue  # genuine gap stays missing
                rows.append({**base, "timestamp_utc": start + (pos - 1) * step,
                             "resolution": res_text, "duration_minutes": minutes, "value": last})
    return rows


# --------------------------------------------------------------------------
# Bronze listing and Silver writing
# --------------------------------------------------------------------------
def list_raw(dataset: str, ingest_dates: set[str] | None) -> list[dict]:
    prefix = f"raw/entsoe/dataset={dataset}/"
    objs = []
    for page in S3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for o in page.get("Contents", []):
            if not o["Key"].endswith(".xml"):
                continue
            if ingest_dates and not any(f"/ingest_date={d}/" in o["Key"] for d in ingest_dates):
                continue
            objs.append(o)
    return objs


def zone_from_key(key: str) -> str:
    return next(p.split("=", 1)[1] for p in key.split("/") if p.startswith("zone="))


def build_frame(dataset: str, objs: list[dict]) -> pd.DataFrame:
    frames = []
    for o in objs:
        key = o["Key"]
        try:
            body = S3.get_object(Bucket=BUCKET, Key=key)["Body"].read()
            rows = parse_entsoe(body, dataset, zone_from_key(key))
        except Exception:
            LOG.exception("Could not parse %s; skipped", key)
            continue
        if rows:
            df = pd.DataFrame(rows)
            df["ingested_at"] = o["LastModified"]
            df["source_key"] = key
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    df = pd.concat(frames, ignore_index=True)
    df = df.rename(columns={"value": DATASETS[dataset]["value"]})
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    df["ingested_at"] = pd.to_datetime(df["ingested_at"], utc=True)
    return df


def dedupe(df: pd.DataFrame, dataset: str) -> pd.DataFrame:
    key = DATASETS[dataset]["key"]
    return (df.sort_values("ingested_at")
              .drop_duplicates(subset=key, keep="last")
              .sort_values(key)
              .reset_index(drop=True))


def finalize(df: pd.DataFrame, dataset: str) -> pd.DataFrame:
    cfg = DATASETS[dataset]
    df = df.drop(columns=[c for c in df.columns if c.startswith("qc_flag_")])
    df = apply_qc(df, cfg["value"], cfg["qc"], cfg["group"])
    df["year"] = df["timestamp_utc"].dt.year.astype(str)
    # Athena/Glue: tz-naive UTC timestamps (column name states the zone)
    for col in ("timestamp_utc", "ingested_at"):
        df[col] = df[col].dt.tz_convert("UTC").dt.tz_localize(None)
    return df


def silver_path(dataset: str) -> str:
    return f"s3://{BUCKET}/clean/entsoe_{dataset}/"


def read_existing(dataset: str, years: list[str]) -> pd.DataFrame:
    frames = []
    for y in years:
        path = f"{silver_path(dataset)}year={y}/"
        if wr.s3.list_objects(path):
            part = wr.s3.read_parquet(path)
            part["timestamp_utc"] = pd.to_datetime(part["timestamp_utc"]).dt.tz_localize("UTC")
            part["ingested_at"] = pd.to_datetime(part["ingested_at"]).dt.tz_localize("UTC")
            frames.append(part)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def write_silver(df: pd.DataFrame, dataset: str, mode: str) -> None:
    wr.s3.to_parquet(
        df=df, path=silver_path(dataset), dataset=True, mode=mode,
        partition_cols=["year"], database=DATABASE, table=f"entsoe_{dataset}",
        compression="snappy",
        glue_table_settings={"description": f"Silver ENTSO-E {dataset}: UTC, deduplicated, "
                                            "QC-flagged (see transformations/bronze_to_silver.py)"},
    )


def process(dataset: str, mode: str, ingest_dates: set[str] | None) -> dict:
    objs = list_raw(dataset, None if mode == "rebuild" else ingest_dates)
    LOG.info("%s: %d raw files to process", dataset, len(objs))
    if not objs:
        return {"dataset": dataset, "raw_files": 0, "rows": 0}
    new = build_frame(dataset, objs)
    if new.empty:
        return {"dataset": dataset, "raw_files": len(objs), "rows": 0}
    years = sorted(new["timestamp_utc"].dt.year.astype(str).unique())
    if mode == "rebuild":
        combined, write_mode = new, "overwrite"
    else:  # merge with what Silver already holds for the affected years
        existing = read_existing(dataset, years)
        combined = pd.concat([existing.drop(columns=["year"], errors="ignore"), new], ignore_index=True)
        write_mode = "overwrite_partitions"
    out = finalize(dedupe(combined, dataset), dataset)
    write_silver(out, dataset, write_mode)
    flagged = int(out["qc_flag_any"].sum())
    LOG.info("%s: wrote %d rows for years %s (%d QC-flagged)", dataset, len(out), years, flagged)
    return {"dataset": dataset, "raw_files": len(objs), "rows": len(out),
            "years": years, "qc_flagged": flagged}


def ensure_database() -> None:
    if DATABASE not in wr.catalog.databases()["Database"].values:
        wr.catalog.create_database(DATABASE, description="SwissEnergy data lake (Silver/Gold)")


def lambda_handler(event, context):
    event = event or {}
    mode = event.get("mode", "incremental")
    today = datetime.now(timezone.utc).date()
    ingest_dates = set(event.get("ingest_dates") or
                       [today.isoformat(), (today - timedelta(days=1)).isoformat()])
    datasets = event.get("datasets", list(DATASETS))
    LOG.info("Start: mode=%s datasets=%s ingest_dates=%s", mode, datasets,
             sorted(ingest_dates) if mode != "rebuild" else "all")
    ensure_database()
    results, errors = [], []
    for ds in datasets:
        try:
            results.append(process(ds, mode, ingest_dates))
        except Exception as err:
            LOG.exception("Failed dataset %s", ds)
            errors.append({"dataset": ds, "error": str(err)[:300]})
    LOG.info("Summary: %s errors=%s", results, errors)
    if errors:
        raise RuntimeError(f"bronze_to_silver failed for {errors}")
    return {"mode": mode, "results": results}
