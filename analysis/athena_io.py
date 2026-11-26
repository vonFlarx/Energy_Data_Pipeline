"""Read Athena query results into pandas (shared by the RQ analysis scripts).

Plain boto3 (no awswrangler/pyathena needed locally). Column types come from
the Athena result metadata: booleans -> bool, numbers -> float/int,
date/timestamp -> datetime64. Results are small (weekly grain), so they are
paged through get_query_results instead of downloading the CSV.

``publish_table`` goes the other way: it writes a small result DataFrame as
CSV to ``s3://<bucket>/results/<table>/`` and (re)creates a matching
external table in the ``swissenergy`` Glue database, so the analysis results
can be read from Athena next to the Gold views (Tableau, QuickSight, ...).

Credentials come from the default boto3 chain (``aws sso login``).
"""

from __future__ import annotations

import datetime as dt
import time

import boto3
import pandas as pd

REGION = "us-east-1"
DATABASE = "swissenergy"
BUCKET = "swissenergy-dl-353400075932"
RESULTS = f"s3://{BUCKET}/athena-results/"
PUBLISH_PREFIX = "results"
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


def _athena_type(s: pd.Series) -> str:
    if pd.api.types.is_bool_dtype(s):
        return "boolean"
    if pd.api.types.is_integer_dtype(s):
        return "bigint"
    if pd.api.types.is_float_dtype(s):
        return "double"
    if pd.api.types.is_datetime64_any_dtype(s):
        return "date" if (s.dropna() == s.dropna().dt.normalize()).all() else "timestamp"
    values = s.dropna()
    if len(values) and values.map(lambda v: isinstance(v, dt.date)
                                  and not isinstance(v, dt.datetime)).all():
        return "date"
    return "string"


def publish_table(df: pd.DataFrame, table: str, comment: str = "") -> str:
    """Write ``df`` to S3 as CSV and (re)create ``swissenergy.<table>`` over it.

    The table is dropped and recreated on every call, so the schema always
    matches the DataFrame. Only the one CSV under the table's prefix is
    replaced; nothing else in the bucket is touched. String values must not
    contain commas (plain delimited CSV, no quoting).
    """
    df = df.reset_index(drop=True)
    types = {c: _athena_type(df[c]) for c in df.columns}
    for c, t in types.items():
        if t == "string" and df[c].astype(str).str.contains(",").any():
            raise ValueError(f"{table}.{c}: string values contain commas")
        if t == "date":
            df[c] = pd.to_datetime(df[c]).dt.strftime("%Y-%m-%d")
        elif t == "timestamp":
            df[c] = pd.to_datetime(df[c]).dt.strftime("%Y-%m-%d %H:%M:%S")
        elif t == "boolean":
            df[c] = df[c].map({True: "true", False: "false"})

    prefix = f"{PUBLISH_PREFIX}/{table}/"
    body = df.to_csv(index=False, na_rep="", float_format="%.10g", lineterminator="\n")
    S3.put_object(Bucket=BUCKET, Key=f"{prefix}{table}.csv", Body=body.encode("utf-8"),
                  ContentType="text/csv")

    cols = ",\n  ".join(f"`{c}` {t}" for c, t in types.items())
    execute(f"DROP TABLE IF EXISTS {DATABASE}.{table}")
    execute(f"""CREATE EXTERNAL TABLE {DATABASE}.{table} (
  {cols}
)
COMMENT '{comment.replace("'", "")}'
ROW FORMAT DELIMITED FIELDS TERMINATED BY ','
STORED AS TEXTFILE
LOCATION 's3://{BUCKET}/{prefix}'
TBLPROPERTIES ('skip.header.line.count'='1', 'serialization.null.format'='')""")
    print(f"published {DATABASE}.{table}: {len(df)} rows -> s3://{BUCKET}/{prefix}")
    return f"{DATABASE}.{table}"
