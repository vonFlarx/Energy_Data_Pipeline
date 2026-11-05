"""Silver: ENTSO-E prices, load and generation.

Tables (one row per interval, UTC, never resampled, partitioned by year):
    entsoe_prices      timestamp_utc, zone, sequence, price_eur_mwh, currency, ...
    entsoe_load        timestamp_utc, zone, load_mw, ...
    entsoe_generation  timestamp_utc, zone, psr_type, psr_name, direction, generation_mw, ...
Common columns: resolution (PT15M/PT60M), duration_minutes, curve_type,
ingested_at, source_key, qc_flag_*.

Rules:
* ``duration_minutes`` comes from each period's own resolution, so the
  switch to 15-minute products needs no special handling.
* Compressed curves (curveType A03): omitted positions repeat the previous
  value and are forward-filled; genuine gaps (A01) stay missing.
* ENTSO-E answers with whole CET delivery days, so ingestions overlap;
  duplicates on the natural key are removed, latest ingestion wins.
* DE_LU has two parallel price series (classification sequence 1 and 2);
  both are kept, distinguished by ``sequence``. Use sequence 1 until
  sequence 2 is identified.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

import pandas as pd

import silver_common as sc
from qc_engine import QCRule, apply_qc

LOG = sc.LOG

PSR_NAMES = {
    "B01": "Biomass", "B02": "Fossil Brown coal/Lignite", "B03": "Fossil Coal-derived gas",
    "B04": "Fossil Gas", "B05": "Fossil Hard coal", "B06": "Fossil Oil", "B07": "Fossil Oil shale",
    "B08": "Fossil Peat", "B09": "Geothermal", "B10": "Hydro Pumped Storage",
    "B11": "Hydro Run-of-river and poundage", "B12": "Hydro Water Reservoir", "B13": "Marine",
    "B14": "Nuclear", "B15": "Other renewable", "B16": "Solar", "B17": "Waste",
    "B18": "Wind Offshore", "B19": "Wind Onshore", "B20": "Other", "B25": "Energy storage",
}

# dataset -> natural key (dedup), value column, QC thresholds, series grouping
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
# Silver
# --------------------------------------------------------------------------
def build_frame(dataset: str, objs: list[dict]) -> pd.DataFrame:
    frames = []
    for o in objs:
        key = o["Key"]
        try:
            rows = parse_entsoe(sc.read_bytes(key), dataset, sc.partition_value(key, "zone"))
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
    df = pd.concat(frames, ignore_index=True).rename(columns={"value": DATASETS[dataset]["value"]})
    df["timestamp_utc"] = pd.to_datetime(df["timestamp_utc"], utc=True)
    return df


def process(dataset: str, rebuild: bool, ingest_dates: set[str]) -> dict:
    cfg = DATASETS[dataset]
    objs = sc.list_raw(f"raw/entsoe/dataset={dataset}/", ".xml", None if rebuild else ingest_dates)
    LOG.info("entsoe %s: %d raw files", dataset, len(objs))
    new = build_frame(dataset, objs)
    result = sc.merge_by_year(
        new, f"entsoe_{dataset}", cfg["key"], "timestamp_utc",
        finalize=lambda df: apply_qc(df, cfg["value"], cfg["qc"], cfg["group"]),
        description=f"Silver ENTSO-E {dataset}: UTC, deduplicated, QC-flagged",
        rebuild=rebuild)
    return {**result, "raw_files": len(objs)}


def run(rebuild: bool, ingest_dates: set[str], event: dict) -> list[dict]:
    return [process(ds, rebuild, ingest_dates) for ds in event.get("datasets", list(DATASETS))]
