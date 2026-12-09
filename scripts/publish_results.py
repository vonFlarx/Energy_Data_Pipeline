"""Publish the RQ1/RQ2 model results to Athena, next to the Gold tables.

The models run locally in Python (analysis/), so their results are not part
of the automatic Gold build. This script refits them on the current Gold data
and writes three small tables, so the dashboard reads everything from Athena:

    gold_rq1_effects       RQ1 winter/summer effect per driver and robustness
                           specification (EUR/MWh per unit and per SD, 95% CI)
    gold_rq2_predictions   RQ2 test-period forecasts per model, region, horizon
    gold_rq2_scores        RQ2 MAE/RMSE per model, region, horizon, training window
    gold_bq2_analog_years  BQ2 past years ranked by similarity to this year, premium that followed
    gold_bq3_reservoir_band  BQ3 weekly fill per region vs. min/mean/max of the previous 10 years
    gold_bq4_lag_profile   BQ4 correlation of precipitation anomaly with storage change L weeks later
    gold_bq5_rolling_effects  BQ5 RQ1 winter effects on rolling 3-year windows

Each table is one Parquet file under s3://<bucket>/gold/results/<table>/,
replaced on every run (DROP + CREATE EXTERNAL TABLE). The Gold Lambda never
touches gold/results/, so these tables survive the daily Gold rebuild.

Rerun after a model change or before a presentation:
    python scripts/publish_results.py
"""

from __future__ import annotations

import io
import sys
from pathlib import Path

import boto3
import pandas as pd
import pyarrow as pa
import pyarrow.parquet as pq

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
sys.path.insert(0, str(ROOT / "scripts"))
from athena_io import read_sql  # noqa: E402
from export_gold import rq1_effects, rq2_results  # noqa: E402

REGION = "us-east-1"
BUCKET = "swissenergy-dl-353400075932"
DATABASE = "swissenergy"
PREFIX = "gold/results"
S3 = boto3.client("s3", region_name=REGION)

DATE_COLUMNS = {"issued_week", "target_week", "week_start", "analog_week", "reference_week",
                "window_start", "window_end", "window_mid"}
# Arrow type -> Athena type (text columns are mapped to string separately)
ATHENA_TYPES = {"int64": "bigint", "int32": "int", "double": "double", "float": "float",
                "bool": "boolean", "date32[day]": "date"}


def publish(df: pd.DataFrame, table: str, description: str) -> None:
    df = df.copy()
    for col in DATE_COLUMNS & set(df.columns):
        df[col] = pd.to_datetime(df[col]).dt.date
    arrow = pa.Table.from_pandas(df, preserve_index=False)
    buf = io.BytesIO()
    pq.write_table(arrow, buf, compression="snappy")
    prefix = f"{PREFIX}/{table}/"
    old = S3.list_objects_v2(Bucket=BUCKET, Prefix=prefix).get("Contents", [])
    if old:
        S3.delete_objects(Bucket=BUCKET, Delete={"Objects": [{"Key": o["Key"]} for o in old]})
    S3.put_object(Bucket=BUCKET, Key=f"{prefix}{table}.parquet", Body=buf.getvalue())

    columns = []
    for field in arrow.schema:
        text = pa.types.is_string(field.type) or pa.types.is_large_string(field.type)
        kind = "string" if text else ATHENA_TYPES.get(str(field.type))
        if kind is None:
            raise TypeError(f"{table}.{field.name}: no Athena type for {field.type}")
        columns.append(f"`{field.name}` {kind}")
    read_sql(f"DROP TABLE IF EXISTS {DATABASE}.{table}")
    read_sql(f"CREATE EXTERNAL TABLE {DATABASE}.{table} ({', '.join(columns)}) "
             f"COMMENT '{description}' STORED AS PARQUET "
             f"LOCATION 's3://{BUCKET}/{prefix}'")
    n = read_sql(f"SELECT count(*) AS n FROM {DATABASE}.{table}")["n"].iloc[0]
    print(f"{DATABASE}.{table}: {n} rows")


def main() -> int:
    publish(rq1_effects(), "gold_rq1_effects",
            "RQ1 winter and summer effects per driver and robustness specification")
    preds, scores = rq2_results()
    publish(preds, "gold_rq2_predictions", "RQ2 reservoir forecasts on the 2024-2026 test period")
    publish(scores, "gold_rq2_scores", "RQ2 forecast errors per model, region, horizon and training window")
    import business_questions as bq
    res = bq.run()
    publish(res["analogs"], "gold_bq2_analog_years", "BQ2 past years ranked by similarity to this year")
    publish(res["band"], "gold_bq3_reservoir_band", "BQ3 reservoir fill vs. the previous 10 years per region")
    publish(res["lags"], "gold_bq4_lag_profile", "BQ4 precipitation to storage-change lag profile per region")
    publish(res["rolling"], "gold_bq5_rolling_effects", "BQ5 RQ1 winter effects on rolling 3-year windows")
    return 0


if __name__ == "__main__":
    sys.exit(main())
