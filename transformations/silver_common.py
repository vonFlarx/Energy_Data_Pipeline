"""Shared helpers for the Bronze -> Silver transformations.

* listing / reading Bronze objects
* writing Silver tables as Parquet under ``clean/<table>/`` and registering
  them in the Glue catalog (database ``swissenergy``)
* ``merge_by_year``: incremental upsert into year partitions
  (read affected partitions, add new rows, deduplicate with the latest
  ingestion winning, re-run QC, overwrite only those partitions)
* the canton -> SFOE reservoir region mapping used by all station tables
"""

from __future__ import annotations

import logging
import os
from datetime import datetime, timedelta, timezone
from typing import Callable

import awswrangler as wr
import boto3
import pandas as pd

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

BUCKET = os.environ.get("BUCKET", "swissenergy-dl-353400075932")
DATABASE = os.environ.get("GLUE_DATABASE", "swissenergy")
S3 = boto3.client("s3")

# SFOE reports reservoir storage for these regions (column prefixes in ogd17).
SFOE_REGION_BY_CANTON = {"VS": "Wallis", "GR": "Graubuenden", "TI": "Tessin"}
SWISS_CANTONS = {"AG", "AI", "AR", "BE", "BL", "BS", "FR", "GE", "GL", "GR", "JU", "LU", "NE",
                 "NW", "OW", "SG", "SH", "SO", "SZ", "TG", "TI", "UR", "VD", "VS", "ZG", "ZH"}


def sfoe_region(canton) -> str | None:
    """Map a canton to the SFOE reservoir region. This approximates the real
    hydrological catchments by canton borders; stations abroad (e.g. FL) get None."""
    if not isinstance(canton, str):
        return None
    canton = canton.strip().upper()
    if canton in SFOE_REGION_BY_CANTON:
        return SFOE_REGION_BY_CANTON[canton]
    return "UebrigCH" if canton in SWISS_CANTONS else None


# --------------------------------------------------------------------------
# Bronze access
# --------------------------------------------------------------------------
def list_raw(prefix: str, suffix: str | None = None,
             ingest_dates: set[str] | None = None) -> list[dict]:
    objs = []
    for page in S3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET, Prefix=prefix):
        for o in page.get("Contents", []):
            key = o["Key"]
            if suffix and not key.endswith(suffix):
                continue
            if ingest_dates and not any(f"/ingest_date={d}/" in key for d in ingest_dates):
                continue
            objs.append(o)
    return objs


def latest_per(objs: list[dict], group: Callable[[str], object]) -> list[dict]:
    """The most recently written object per group (group computed from the key)."""
    best: dict = {}
    for o in objs:
        g = group(o["Key"])
        if g not in best or o["LastModified"] > best[g]["LastModified"]:
            best[g] = o
    return list(best.values())


def partition_value(key: str, name: str) -> str | None:
    return next((p.split("=", 1)[1] for p in key.split("/") if p.startswith(f"{name}=")), None)


def read_bytes(key: str) -> bytes:
    return S3.get_object(Bucket=BUCKET, Key=key)["Body"].read()


def default_ingest_dates(event: dict) -> set[str]:
    if event.get("ingest_dates"):
        return set(event["ingest_dates"])
    today = datetime.now(timezone.utc).date()
    return {today.isoformat(), (today - timedelta(days=1)).isoformat()}


# --------------------------------------------------------------------------
# Silver writing
# --------------------------------------------------------------------------
def table_path(table: str) -> str:
    return f"s3://{BUCKET}/clean/{table}/"


def ensure_database() -> None:
    if DATABASE not in wr.catalog.databases()["Database"].values:
        wr.catalog.create_database(DATABASE, description="SwissEnergy data lake (Silver/Gold)")


def to_naive_utc(df: pd.DataFrame) -> pd.DataFrame:
    """Athena/Glue store timestamps without zone; ours are UTC by convention."""
    for col in df.columns:
        if isinstance(df[col].dtype, pd.DatetimeTZDtype):
            df[col] = df[col].dt.tz_convert("UTC").dt.tz_localize(None)
    return df


# Glue catalog metadata on every Silver table (owner, layer, source, refresh),
# visible as table properties in the Glue console and in SHOW TBLPROPERTIES.
OWNER = "SwissEnergy team HSLU DLDW (Max, Stefan, Florian)"
SOURCE_BY_PREFIX = {"entsoe": "ENTSO-E Transparency Platform", "meteoswiss": "MeteoSwiss Open Data",
                    "slf": "SLF / EnviDat (IMIS, study plots)", "sfoe": "SFOE / BFE ogd17",
                    "worldbank": "World Bank Pink Sheet"}


def table_parameters(table: str) -> dict:
    source = SOURCE_BY_PREFIX.get(table.split("_", 1)[0], "")
    return {"owner": OWNER, "layer": "silver", "source": source,
            "refresh": "incremental, daily 15:30 UTC (swissenergy-bronze-to-silver)",
            "quality": "rows never dropped; qc_flag_* columns mark suspicious values"}


def write_table(df: pd.DataFrame, table: str, mode: str, description: str,
                partition_cols: list[str] | None = None, dtype: dict | None = None) -> None:
    wr.s3.to_parquet(
        df=to_naive_utc(df), path=table_path(table), dataset=True, mode=mode,
        partition_cols=partition_cols, database=DATABASE, table=table, dtype=dtype,
        compression="snappy",
        glue_table_settings={"description": description, "parameters": table_parameters(table)},
    )
    LOG.info("Wrote %d rows to %s (%s)", len(df), table, mode)


def normalize(df: pd.DataFrame, time_col: str, utc_cols: tuple[str, ...]) -> pd.DataFrame:
    """Bring freshly parsed rows and rows read back from Parquet to the same
    types before they are combined:
    * Arrow/nullable extension dtypes -> plain numpy (float64, bool, object),
      which all QC operations support
    * ``time_col`` -> naive UTC datetime64 (dates stay at midnight)
    * ``utc_cols`` (instants such as ingested_at) -> tz-aware UTC
    """
    df = df.copy()
    for col in df.columns:
        dt = df[col].dtype
        if not (isinstance(dt, pd.ArrowDtype) or pd.api.types.is_extension_array_dtype(dt)):
            continue
        if col == time_col or col in utc_cols or isinstance(dt, pd.DatetimeTZDtype):
            continue  # handled below
        if pd.api.types.is_bool_dtype(dt):
            df[col] = df[col].astype("boolean").fillna(False).astype(bool)
        elif pd.api.types.is_integer_dtype(dt) or pd.api.types.is_float_dtype(dt):
            df[col] = df[col].astype("float64")
        else:
            df[col] = df[col].astype(object).where(df[col].notna(), None)
    df[time_col] = pd.to_datetime(df[time_col].astype(object), utc=True).dt.tz_localize(None)
    for col in utc_cols:
        if col in df:
            df[col] = pd.to_datetime(df[col].astype(object), utc=True)
    return df


def read_years(table: str, years: list[str]) -> pd.DataFrame:
    frames = []
    for y in years:
        path = f"{table_path(table)}year={y}/"
        if wr.s3.list_objects(path):
            frames.append(wr.s3.read_parquet(path))
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def merge_by_year(new: pd.DataFrame, table: str, key_cols: list[str], time_col: str,
                  finalize: Callable[[pd.DataFrame], pd.DataFrame], description: str,
                  rebuild: bool, dtype: dict | None = None,
                  timestamp_cols: tuple[str, ...] = (), write_mode: str | None = None) -> dict:
    """Upsert ``new`` rows into ``table`` partitioned by year of ``time_col``.

    ``finalize`` re-applies derived columns (QC flags) to the merged data.
    Columns listed in ``timestamp_cols`` and ``ingested_at`` are UTC instants;
    ``time_col`` is normalised with pandas (date or timestamp).
    ``write_mode`` overrides the default ("overwrite" on rebuild, else
    "overwrite_partitions"); batched rebuilds pass "append" after the first
    batch."""
    if new.empty:
        return {"table": table, "rows": 0}
    utc_cols = ("ingested_at", *timestamp_cols)
    new = normalize(new, time_col, utc_cols)
    years = sorted(new[time_col].dt.year.astype(str).unique())
    combined = new
    if not rebuild:
        existing = read_years(table, years)
        if not existing.empty:
            drop = [c for c in existing.columns if c.startswith("qc_") or c == "year"]
            existing = normalize(existing.drop(columns=drop), time_col, utc_cols)
            combined = pd.concat([existing, new], ignore_index=True)
    combined = (combined.sort_values("ingested_at")
                        .drop_duplicates(subset=key_cols, keep="last")
                        .sort_values(key_cols)
                        .reset_index(drop=True))
    out = finalize(combined)
    out["year"] = out[time_col].dt.year.astype(str)
    mode = write_mode or ("overwrite" if rebuild else "overwrite_partitions")
    write_table(out, table, mode, description, partition_cols=["year"], dtype=dtype)
    flagged = int(out["qc_flag_any"].sum()) if "qc_flag_any" in out else None
    return {"table": table, "rows": len(out), "years": f"{years[0]}..{years[-1]}",
            "qc_flagged": flagged}
