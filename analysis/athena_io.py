"""Read Athena query results into pandas (shared by the RQ analysis scripts).

Plain boto3 (no awswrangler/pyathena needed locally). Column types come from
the Athena result metadata: booleans -> bool, numbers -> float/int,
date/timestamp -> datetime64. Results are small (weekly grain), so they are
paged through get_query_results instead of downloading the CSV.

Credentials come from the default boto3 chain (``aws sso login``).
"""

from __future__ import annotations

import time

import boto3
import pandas as pd

REGION = "us-east-1"
DATABASE = "swissenergy"
BUCKET = "swissenergy-dl-353400075932"
RESULTS = f"s3://{BUCKET}/athena-results/"
NUMERIC = {"double", "float", "real", "decimal", "bigint", "integer", "int", "smallint", "tinyint"}

ATHENA = boto3.client("athena", region_name=REGION)
S3 = boto3.client("s3", region_name=REGION)


def execute(sql: str) -> str:
    """Run one statement and wait for it; returns the query execution id."""
    qid = ATHENA.start_query_execution(
        QueryString=sql, QueryExecutionContext={"Database": DATABASE},
        ResultConfiguration={"OutputLocation": RESULTS})["QueryExecutionId"]
    while True:
        status = ATHENA.get_query_execution(QueryExecutionId=qid)["QueryExecution"]["Status"]
        if status["State"] in ("SUCCEEDED", "FAILED", "CANCELLED"):
            break
        time.sleep(1)
    if status["State"] != "SUCCEEDED":
        raise RuntimeError(f"{status['State']}: {status.get('StateChangeReason')}")
    return qid


def read_sql(sql: str) -> pd.DataFrame:
    qid = execute(sql)
    columns, rows = None, []
    for page in ATHENA.get_paginator("get_query_results").paginate(QueryExecutionId=qid):
        if columns is None:
            columns = page["ResultSet"]["ResultSetMetadata"]["ColumnInfo"]
            page_rows = page["ResultSet"]["Rows"][1:]  # first row of the first page = header
        else:
            page_rows = page["ResultSet"]["Rows"]
        rows += [[c.get("VarCharValue") for c in r["Data"]] for r in page_rows]

    df = pd.DataFrame(rows, columns=[c["Name"] for c in columns])
    for info in columns:
        name, kind = info["Name"], info["Type"].lower()
        if kind == "boolean":
            df[name] = df[name].map({"true": True, "false": False})
        elif kind in NUMERIC:
            df[name] = pd.to_numeric(df[name])
        elif kind.startswith(("date", "timestamp")):
            df[name] = pd.to_datetime(df[name])
    return df
