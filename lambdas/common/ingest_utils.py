"""Shared helpers for all ingestion Lambdas (Bronze layer).

The deploy script copies this file into every Lambda package, so each
function can simply ``import ingest_utils``. Standard library + boto3 only.

Bronze conventions (see project_guidelines.md):
* append-only: every object key carries the ingestion timestamp, nothing is
  ever overwritten
* key layout: raw/<source>/<dataset partitions>/ingest_date=YYYY-MM-DD/<file>
* payloads are stored byte-for-byte as received (XML, JSON, CSV, XLSX)
"""

from __future__ import annotations

import logging
import os
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone

import boto3

LOG = logging.getLogger()
LOG.setLevel(logging.INFO)

USER_AGENT = "swissenergy-dl/1.0 (HSLU Data Lake student project)"
RETRY_CODES = {429, 500, 502, 503, 504, 599}  # 599: ENTSO-E gateway timeout

_S3 = None


def s3():
    """Lazily created S3 client (thread-safe, reused across invocations)."""
    global _S3
    if _S3 is None:
        _S3 = boto3.client("s3")
    return _S3


def bucket() -> str:
    return os.environ["BUCKET"]


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def ingest_partition(ts: datetime | None = None) -> str:
    return f"ingest_date={(ts or now_utc()):%Y-%m-%d}"


def ingest_stamp(ts: datetime | None = None) -> str:
    """Compact UTC timestamp used in file names, e.g. 20261105T123000Z."""
    return f"{(ts or now_utc()):%Y%m%dT%H%M%SZ}"


class NotFound(Exception):
    """HTTP 404 - the resource does not exist (not retried)."""


def http_get(url: str, *, timeout: int = 60, retries: int = 4,
             headers: dict | None = None, secret: str | None = None) -> bytes:
    """GET a URL and return the body, retrying on rate limits and 5xx.

    ``secret`` (e.g. an API token embedded in the URL) is masked in every log
    line and error message.
    """
    shown = url.replace(secret, "***") if secret else url
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, **(headers or {})})
    for attempt in range(1, retries + 1):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except urllib.error.HTTPError as err:
            if err.code == 404:
                raise NotFound(shown) from None
            if err.code in RETRY_CODES and attempt < retries:
                wait = 2 ** attempt * 5
                LOG.warning("HTTP %s for %s, retry %s in %ss", err.code, shown, attempt, wait)
                time.sleep(wait)
                continue
            body = err.read()[:3000].decode("utf-8", errors="replace")
            raise RuntimeError(f"HTTP {err.code} for {shown}: {body}") from None
        except (urllib.error.URLError, TimeoutError, ConnectionError) as err:
            if attempt < retries:
                wait = 2 ** attempt * 5
                LOG.warning("Network error for %s (%s), retry %s in %ss", shown, err, attempt, wait)
                time.sleep(wait)
                continue
            raise RuntimeError(f"Network error for {shown}: {err}") from None
    raise RuntimeError("unreachable")


def stream_to_s3(url: str, key: str, content_type: str, *, timeout: int = 120) -> int:
    """Stream a (large) download straight into S3 without holding it in memory."""
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        counter = _CountingReader(resp)
        s3().upload_fileobj(counter, bucket(), key, ExtraArgs={"ContentType": content_type})
    LOG.info("Streamed %s -> s3://%s/%s (%d bytes)", url, bucket(), key, counter.n)
    return counter.n


class _CountingReader:
    def __init__(self, raw):
        self.raw, self.n = raw, 0

    def read(self, size: int = -1) -> bytes:
        chunk = self.raw.read(size)
        self.n += len(chunk)
        return chunk


def put_raw(key: str, body: bytes, content_type: str, metadata: dict | None = None) -> str:
    """Write one Bronze object. Keys are unique per run, so this never overwrites."""
    s3().put_object(Bucket=bucket(), Key=key, Body=body, ContentType=content_type,
                    Metadata={k: str(v) for k, v in (metadata or {}).items()})
    LOG.info("Wrote s3://%s/%s (%d bytes)", bucket(), key, len(body))
    return key


def finish(source: str, results: list[dict]) -> dict:
    """Log a run summary and fail the invocation if anything failed.

    Raising after all work is done keeps partial results in S3, marks the run
    as failed in CloudWatch (Errors metric) and lets EventBridge's async retry
    kick in. Re-running is safe because Bronze is append-only and Silver
    deduplicates.
    """
    errors = [r for r in results if r.get("status") == "error"]
    summary = {"source": source, "items": len(results), "errors": len(errors),
               "results": results}
    LOG.info("Run summary: %s", summary)
    if errors:
        raise RuntimeError(f"{source}: {len(errors)} of {len(results)} items failed: "
                           f"{[e.get('item') for e in errors][:10]}")
    return summary
