"""One-off historical backfill into the Bronze layer (Task 1.1).

Runs the deployed ingestion Lambdas with historical events; nothing is
fetched from this machine, so it only needs AWS credentials:

* entsoe      2015-01-01 .. today, one invocation per calendar year (the
              API allows up to one year per request and is slow per
              request, so yearly windows are ~12x faster than monthly).
              A failed year is retried month by month.
              DE prices: zone DE_AT_LU until 2018-09-30, DE_LU from
              2018-10-01 (bidding-zone split); 2018 requests both.
* meteoswiss  kind=historical: full daily history of all stations
* slf         kind=historical: full IMIS daily snow + study plot history

SFOE and the World Bank Pink Sheet are full snapshots on every run, so
their normal Lambda run already contains all history.

Re-running is safe: Bronze is append-only and Silver deduplicates.

Usage:
    python scripts/backfill_2015_2026.py                     # all sources
    python scripts/backfill_2015_2026.py entsoe --from 2020  # selected
"""

from __future__ import annotations

import argparse
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date, timedelta

import boto3
from botocore.config import Config

REGION = "us-east-1"
FN = "swissenergy-{}-ingest"
ZONES = {"CH": "10YCH-SWISSGRIDZ", "FR": "10YFR-RTE------C", "IT_NORD": "10Y1001A1001A73I"}
DE_AT_LU = {"DE_AT_LU": "10Y1001A1001A63L"}   # until 2018-09-30
DE_LU = {"DE_LU": "10Y1001A1001A82H"}         # from 2018-10-01

LAMBDA = boto3.client("lambda", region_name=REGION,
                      config=Config(read_timeout=910, connect_timeout=10,
                                    retries={"max_attempts": 0}))


def invoke(source: str, payload: dict) -> tuple[bool, str]:
    resp = LAMBDA.invoke(FunctionName=FN.format(source), Payload=json.dumps(payload).encode())
    body = json.loads(resp["Payload"].read() or "{}")
    if resp.get("FunctionError"):
        return False, str(body.get("errorMessage", body))[:400]
    return True, json.dumps({k: v for k, v in body.items() if k != "results"})[:300]


def entsoe_zones(start: date, end: date) -> dict:
    zones = dict(ZONES)
    if start < date(2018, 10, 1):
        zones |= DE_AT_LU
    if end > date(2018, 10, 1):
        zones |= DE_LU
    return zones


def entsoe_window(start: date, end: date) -> tuple[bool, str]:
    payload = {"start": start.isoformat(), "end": end.isoformat(),
               "zones": entsoe_zones(start, end)}
    return invoke("entsoe", payload)


def month_starts(start: date, end: date):
    d = start
    while d < end:
        nxt = date(d.year + (d.month == 12), d.month % 12 + 1, 1)
        yield d, min(nxt, end)
        d = nxt


def backfill_entsoe(first_year: int, workers: int) -> list[str]:
    end_all = date.today() + timedelta(days=2)
    years = [(date(y, 1, 1), min(date(y + 1, 1, 1), end_all))
             for y in range(first_year, end_all.year + 1)]
    failed = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(entsoe_window, s, e): (s, e) for s, e in years}
        for fut in as_completed(futures):
            s, e = futures[fut]
            ok, msg = fut.result()
            print(f"entsoe {s.year}: {'ok' if ok else 'FAILED'} {msg}", flush=True)
            if not ok:
                failed.append((s, e))
    still_failed = []
    for s, e in failed:  # retry failed years month by month
        months = list(month_starts(s, e))
        with ThreadPoolExecutor(max_workers=workers) as pool:
            for (ms, me), (ok, msg) in zip(months, pool.map(lambda w: entsoe_window(*w), months)):
                print(f"entsoe {ms:%Y-%m}: {'ok' if ok else 'FAILED'} {msg}", flush=True)
                if not ok:
                    still_failed.append(f"entsoe {ms:%Y-%m}")
    return still_failed


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("sources", nargs="*", default=[],
                    choices=[[], "entsoe", "meteoswiss", "slf"])
    ap.add_argument("--from", dest="first_year", type=int, default=2015)
    ap.add_argument("--workers", type=int, default=4, help="parallel ENTSO-E invocations")
    args = ap.parse_args()
    sources = args.sources or ["meteoswiss", "slf", "entsoe"]

    failures = []
    for src in sources:
        if src == "entsoe":
            failures += backfill_entsoe(args.first_year, args.workers)
        else:
            ok, msg = invoke(src, {"kind": "historical"})
            print(f"{src} historical: {'ok' if ok else 'FAILED'} {msg}", flush=True)
            if not ok:
                failures.append(f"{src} historical")
    print("\nDONE" if not failures else f"\nFAILED: {failures}")


if __name__ == "__main__":
    main()
