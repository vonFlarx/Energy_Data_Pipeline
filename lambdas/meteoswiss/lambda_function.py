"""MeteoSwiss ingestion Lambda (Bronze).

Downloads daily station data from MeteoSwiss Open Data (STAC, served from
data.geo.admin.ch) for every station of the configured collections:

* ogd-smn         SwissMetNet automatic weather stations (~158 stations):
                  temperature, precipitation, snow depth, radiation, ...
* ogd-smn-precip  automatic precipitation stations (~140 stations)

Files (semicolon-separated CSV, one per station and granularity):
    <base>/<abbr>/<coll>_<abbr>_d_recent.csv      Jan 1 last year .. yesterday
    <base>/<abbr>/<coll>_<abbr>_d_historical.csv  start of record .. Dec 31 last year

Stored unchanged as
    raw/meteoswiss/collection=<coll>/granularity=d/kind=<recent|historical>/
        ingest_date=YYYY-MM-DD/<abbr>_<ingestStamp>.csv
    raw/meteoswiss/collection=<coll>/kind=meta/ingest_date=.../<meta file>

Source: MeteoSwiss (attribution required, free reuse).

Environment variables
---------------------
BUCKET       target S3 bucket (required)
COLLECTIONS  comma-separated, default "ogd-smn,ogd-smn-precip"
WORKERS      parallel downloads, default 8

Event (all optional)
--------------------
{"kind": "recent" | "historical", "collections": [...], "stations": ["SIO", ...]}
Default kind is "recent" (daily schedule). "historical" is the one-off backfill.
"""

from __future__ import annotations

import csv
import io
import os
from concurrent.futures import ThreadPoolExecutor

import ingest_utils as iu

LOG = iu.LOG
BASE = "https://data.geo.admin.ch/ch.meteoschweiz.{coll}"
META_FILES = ["meta_stations", "meta_parameters", "meta_datainventory"]


def station_list(coll: str, meta_csv: bytes) -> list[str]:
    text = meta_csv.decode("cp1252", errors="replace")
    return [row["station_abbr"] for row in csv.DictReader(io.StringIO(text), delimiter=";")
            if row.get("station_abbr")]


def fetch_meta(coll: str, ingest_ts) -> tuple[list[dict], bytes | None]:
    results, stations_csv = [], None
    for meta in META_FILES:
        fname = f"{coll}_{meta}.csv"
        try:
            body = iu.http_get(f"{BASE.format(coll=coll)}/{fname}")
            key = (f"raw/meteoswiss/collection={coll}/kind=meta/"
                   f"{iu.ingest_partition(ingest_ts)}/{fname[:-4]}_{iu.ingest_stamp(ingest_ts)}.csv")
            iu.put_raw(key, body, "text/csv")
            results.append({"item": f"{coll}/{meta}", "status": "ok"})
            if meta == "meta_stations":
                stations_csv = body
        except Exception as err:
            LOG.exception("Failed meta %s/%s", coll, meta)
            results.append({"item": f"{coll}/{meta}", "status": "error", "error": str(err)[:200]})
    return results, stations_csv


def fetch_station(coll: str, abbr: str, kind: str, ingest_ts) -> dict:
    a = abbr.lower()
    url = f"{BASE.format(coll=coll)}/{a}/{coll}_{a}_d_{kind}.csv"
    item = f"{coll}/{abbr}/{kind}"
    try:
        body = iu.http_get(url, timeout=120)
        key = (f"raw/meteoswiss/collection={coll}/granularity=d/kind={kind}/"
               f"{iu.ingest_partition(ingest_ts)}/{abbr.upper()}_{iu.ingest_stamp(ingest_ts)}.csv")
        iu.s3().put_object(Bucket=iu.bucket(), Key=key, Body=body, ContentType="text/csv")
        return {"item": item, "status": "ok", "bytes": len(body)}
    except iu.NotFound:
        # e.g. a station opened this year has no "historical" file yet
        return {"item": item, "status": "missing"}
    except RuntimeError as err:
        # data.geo.admin.ch is S3-backed: a missing file answers 403 AccessDenied
        if "HTTP 403" in str(err) and "AccessDenied" in str(err):
            return {"item": item, "status": "missing"}
        LOG.exception("Failed %s", item)
        return {"item": item, "status": "error", "error": str(err)[:200]}
    except Exception as err:
        LOG.exception("Failed %s", item)
        return {"item": item, "status": "error", "error": str(err)[:200]}


def lambda_handler(event, context):
    event = event or {}
    kind = event.get("kind", "recent")
    if kind not in ("recent", "historical"):
        raise ValueError(f"kind must be recent or historical, got {kind}")
    colls = event.get("collections") or os.environ.get(
        "COLLECTIONS", "ogd-smn,ogd-smn-precip").split(",")
    workers = int(os.environ.get("WORKERS", "8"))
    LOG.info("Start: kind=%s collections=%s", kind, colls)

    ingest_ts = iu.now_utc()
    results = []
    for coll in colls:
        coll = coll.strip()
        meta_results, stations_csv = fetch_meta(coll, ingest_ts)
        results += meta_results
        stations = event.get("stations") or (station_list(coll, stations_csv) if stations_csv else [])
        LOG.info("%s: %d stations", coll, len(stations))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            results += list(pool.map(lambda s: fetch_station(coll, s, kind, ingest_ts), stations))

    ok = sum(r["status"] == "ok" for r in results)
    missing = [r["item"] for r in results if r["status"] == "missing"]
    LOG.info("Done: %d ok, %d missing %s", ok, len(missing), missing[:20])
    summary = iu.finish("meteoswiss", [r for r in results if r["status"] == "error"]
                        or [{"item": "all", "status": "ok"}])
    summary.update({"files_ok": ok, "files_missing": len(missing), "kind": kind})
    summary.pop("results", None)
    return summary
