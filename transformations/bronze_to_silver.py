"""Bronze -> Silver transformation Lambda (Task 2.2, RQ5).

Entry point for all sources; the per-source logic lives in silver_<source>.py
and the shared I/O in silver_common.py. Runs on the AWS SDK for pandas
Lambda layer and registers every table in the Glue catalog (database
``swissenergy``), so Athena can query it immediately.

Silver tables
-------------
entsoe_prices, entsoe_load, entsoe_generation   (silver_entsoe.py)
meteoswiss_daily, meteoswiss_stations           (silver_meteoswiss.py)
slf_snow_daily, slf_stations                    (silver_slf.py)
sfoe_reservoirs                                 (silver_sfoe.py)
worldbank_commodities                           (silver_worldbank.py)

Common rules: UTC everywhere, ``duration_minutes`` on time series, latest
ingestion wins on duplicate keys, rows are never dropped for quality reasons
but flagged (qc_flag_*; see qc_engine.py).

Event (all optional)
--------------------
{"sources": ["entsoe", "meteoswiss"],   # default: all
 "mode": "incremental" | "rebuild",     # default: incremental
 "ingest_dates": ["2026-11-05"],        # incremental only; default today + yesterday
 "datasets": ["prices"]}                # ENTSO-E only
"rebuild" reprocesses all Bronze data, e.g. after a parser change.
"""

from __future__ import annotations

import time

import silver_common as sc
import silver_entsoe
import silver_meteoswiss
import silver_sfoe
import silver_slf
import silver_worldbank

LOG = sc.LOG
SOURCES = {
    "entsoe": silver_entsoe,
    "meteoswiss": silver_meteoswiss,
    "slf": silver_slf,
    "sfoe": silver_sfoe,
    "worldbank": silver_worldbank,
}


def lambda_handler(event, context):
    event = event or {}
    mode = event.get("mode", "incremental")
    if mode not in ("incremental", "rebuild"):
        raise ValueError(f"mode must be incremental or rebuild, got {mode}")
    rebuild = mode == "rebuild"
    ingest_dates = sc.default_ingest_dates(event)
    sources = event.get("sources", list(SOURCES))
    LOG.info("Start: mode=%s sources=%s ingest_dates=%s", mode, sources,
             "all" if rebuild else sorted(ingest_dates))
    sc.ensure_database()

    results, errors = {}, []
    for name in sources:
        started = time.time()
        try:
            results[name] = SOURCES[name].run(rebuild, ingest_dates, event)
            LOG.info("%s done in %.0fs: %s", name, time.time() - started, results[name])
        except Exception as err:  # keep going with the other sources
            LOG.exception("Failed source %s", name)
            errors.append({"source": name, "error": str(err)[:300]})
    if errors:
        raise RuntimeError(f"bronze_to_silver failed for {errors}; succeeded: {list(results)}")
    return {"mode": mode, "results": results}
