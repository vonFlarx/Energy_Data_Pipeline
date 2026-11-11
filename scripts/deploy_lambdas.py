"""Deploy (create or update) all pipeline Lambdas, their IAM roles and schedules.

Idempotent: run it after every code change. It
1. ensures two least-privilege IAM roles:
   * ``swissenergy-lambda-role``    ingestion: CloudWatch Logs + project bucket
   * ``swissenergy-transform-role`` transformations: the above + Glue catalog
     for the ``swissenergy`` database
2. zips each function's code folder (+ shared modules) and creates or updates
   the function,
3. ensures one EventBridge rule per scheduled function (UTC cron) targeting
   it. The Gold Lambda has no schedule: the Silver Lambda invokes it.

Credentials come from the default boto3 chain: locally the SSO profile
(``aws sso login``), in CI environment variables. Secrets (ENTSOE_TOKEN) are
read from the environment or the local ``.env`` file and never printed.

Usage:
    python scripts/deploy_lambdas.py                 # everything
    python scripts/deploy_lambdas.py entsoe silver   # selected functions
    python scripts/deploy_lambdas.py --no-schedules  # code/config only
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import zipfile
from pathlib import Path

import boto3

ROOT = Path(__file__).resolve().parents[1]
REGION = "us-east-1"
ACCOUNT = "353400075932"
BUCKET = "swissenergy-dl-353400075932"
GLUE_DATABASE = "swissenergy"
RUNTIME = "python3.12"
PANDAS_LAYER = f"arn:aws:lambda:{REGION}:336392948345:layer:AWSSDKPandas-Python312:27"

INGEST_ROLE = "swissenergy-lambda-role"
TRANSFORM_ROLE = "swissenergy-transform-role"
GOLD_FUNCTION = "swissenergy-silver-to-gold"


def ingest(src: str, **cfg) -> dict:
    """Settings for an ingestion Lambda in lambdas/<src>/ (+ lambdas/common/)."""
    return {"name": f"swissenergy-{src}-ingest", "dirs": [f"lambdas/{src}", "lambdas/common"],
            "handler": "lambda_function.lambda_handler", "role": INGEST_ROLE, **cfg}


# key -> settings. Schedules are UTC (EventBridge cron syntax).
FUNCTIONS = {
    # The ENTSO-E API often takes 20-30 s per request, so allow the 15 min maximum.
    "entsoe": ingest("entsoe", timeout=900, memory=512, secrets=["ENTSOE_TOKEN"],
                     schedule="cron(0 15 * * ? *)",    # daily, after all day-ahead results (CH, IT publish later than DE/FR)
                     description="ENTSO-E prices, load, generation -> raw/entsoe"),
    "meteoswiss": ingest("meteoswiss", timeout=600, memory=512, env={"WORKERS": "8"},
                         schedule="cron(0 8 * * ? *)",  # daily, after MeteoSwiss daily values
                         # "recent" files only reach back to Jan 1 of this year, so the
                         # "historical" files must be re-fetched once a year after rollover.
                         extra_schedules={"historical-yearly": ("cron(0 9 15 1 ? *)",
                                                                {"kind": "historical"})},
                         description="MeteoSwiss SMN + precip stations, daily -> raw/meteoswiss"),
    "slf": ingest("slf", timeout=300, memory=512, env={"PERIOD_DAYS": "7"},
                  schedule="cron(0 7 * * ? *)",
                  description="SLF IMIS + study plot snow data -> raw/slf"),
    "sfoe": ingest("sfoe", timeout=60, memory=128,
                   schedule="cron(0 6 ? * THU *)",      # weekly
                   description="SFOE reservoir levels (weekly) -> raw/sfoe"),
    "worldbank": ingest("worldbank", timeout=120, memory=256,
                        schedule="cron(0 6 5 * ? *)",   # monthly, 5th
                        description="World Bank Pink Sheet (monthly) -> raw/worldbank"),
    "silver": {"name": "swissenergy-bronze-to-silver", "dirs": ["transformations"],
               "handler": "bronze_to_silver.lambda_handler", "role": TRANSFORM_ROLE,
               "layers": [PANDAS_LAYER], "timeout": 900, "memory": 3008,  # account maximum
               "env": {"GLUE_DATABASE": GLUE_DATABASE, "GOLD_FUNCTION": GOLD_FUNCTION},
               "schedule": "cron(30 15 * * ? *)",      # daily, after all ingestion runs
               # after the yearly MeteoSwiss historical fetch (Jan 15, 09:00)
               "extra_schedules": {"meteoswiss-rebuild-yearly": (
                   "cron(0 10 15 1 ? *)", {"mode": "rebuild", "sources": ["meteoswiss"]})},
               "description": "Bronze -> Silver (all sources): Parquet in clean/, Glue tables"},
    # No schedule: invoked by the Silver Lambda after every run that wrote rows.
    # Plain boto3 (Athena CTAS does the work), so no pandas layer; ships the SQL file.
    "gold": {"name": GOLD_FUNCTION, "dirs": ["transformations"], "include": ["*.py", "*.sql"],
             "handler": "silver_to_gold.lambda_handler", "role": TRANSFORM_ROLE,
             "timeout": 600, "memory": 256, "env": {"GLUE_DATABASE": GLUE_DATABASE},
             "description": "Silver -> Gold weekly tables (Athena CTAS into gold/) + checks"},
}

TRUST = {"Version": "2012-10-17", "Statement": [{
    "Effect": "Allow", "Principal": {"Service": "lambda.amazonaws.com"},
    "Action": "sts:AssumeRole"}]}
BASE_STATEMENTS = [
    {"Effect": "Allow",
     "Action": ["logs:CreateLogGroup", "logs:CreateLogStream", "logs:PutLogEvents"],
     "Resource": f"arn:aws:logs:{REGION}:{ACCOUNT}:*"},
    {"Effect": "Allow", "Action": ["s3:PutObject", "s3:GetObject", "s3:DeleteObject"],
     "Resource": f"arn:aws:s3:::{BUCKET}/*"},
    {"Effect": "Allow", "Action": ["s3:ListBucket"], "Resource": f"arn:aws:s3:::{BUCKET}"},
]
GLUE_STATEMENT = {
    "Effect": "Allow",
    "Action": ["glue:GetDatabase", "glue:GetDatabases", "glue:CreateDatabase",
               "glue:GetTable", "glue:GetTables", "glue:CreateTable", "glue:UpdateTable",
               "glue:GetPartition", "glue:GetPartitions", "glue:CreatePartition",
               "glue:BatchCreatePartition", "glue:UpdatePartition", "glue:BatchUpdatePartition",
               "glue:DeletePartition", "glue:BatchDeletePartition", "glue:BatchGetPartition"],
    "Resource": [f"arn:aws:glue:{REGION}:{ACCOUNT}:catalog",
                 f"arn:aws:glue:{REGION}:{ACCOUNT}:database/{GLUE_DATABASE}",
                 f"arn:aws:glue:{REGION}:{ACCOUNT}:table/{GLUE_DATABASE}/*"]}
# Gold: Athena runs the CTAS with the caller's permissions (Glue + S3 above),
# DROP TABLE needs DeleteTable (Gold tables only), Silver invokes the Gold Lambda.
GOLD_STATEMENTS = [
    {"Effect": "Allow",
     "Action": ["athena:StartQueryExecution", "athena:GetQueryExecution",
                "athena:GetQueryResults", "athena:StopQueryExecution", "athena:GetWorkGroup"],
     "Resource": f"arn:aws:athena:{REGION}:{ACCOUNT}:workgroup/primary"},
    {"Effect": "Allow", "Action": ["glue:DeleteTable"],
     "Resource": [f"arn:aws:glue:{REGION}:{ACCOUNT}:catalog",
                  f"arn:aws:glue:{REGION}:{ACCOUNT}:database/{GLUE_DATABASE}",
                  f"arn:aws:glue:{REGION}:{ACCOUNT}:table/{GLUE_DATABASE}/gold_*"]},
    {"Effect": "Allow",
     "Action": ["s3:GetBucketLocation", "s3:ListBucketMultipartUploads"],
     "Resource": f"arn:aws:s3:::{BUCKET}"},
    {"Effect": "Allow", "Action": ["s3:AbortMultipartUpload", "s3:ListMultipartUploadParts"],
     "Resource": f"arn:aws:s3:::{BUCKET}/*"},
    {"Effect": "Allow", "Action": ["lambda:InvokeFunction"],
     "Resource": f"arn:aws:lambda:{REGION}:{ACCOUNT}:function:{GOLD_FUNCTION}"},
]
ROLES = {
    INGEST_ROLE: ("Execution role for SwissEnergy ingestion Lambdas", BASE_STATEMENTS),
    TRANSFORM_ROLE: ("Execution role for SwissEnergy transformation Lambdas",
                     [*BASE_STATEMENTS, GLUE_STATEMENT, *GOLD_STATEMENTS]),
}


def read_secret(name: str) -> str:
    if os.environ.get(name):
        return os.environ[name]
    env_file = ROOT / ".env"
    if env_file.exists():
        for line in env_file.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    sys.exit(f"Secret {name} not found in environment or .env")


def ensure_role(iam, role: str) -> str:
    description, statements = ROLES[role]
    try:
        arn = iam.get_role(RoleName=role)["Role"]["Arn"]
        created = False
    except iam.exceptions.NoSuchEntityException:
        arn = iam.create_role(RoleName=role, AssumeRolePolicyDocument=json.dumps(TRUST),
                              Description=description)["Role"]["Arn"]
        created = True
    iam.put_role_policy(RoleName=role, PolicyName=f"{role}-policy",
                        PolicyDocument=json.dumps({"Version": "2012-10-17", "Statement": statements}))
    print(f"role   {role} {'created' if created else 'up to date'}")
    if created:
        time.sleep(10)  # IAM propagation before Lambda can assume the role
    return arn


def build_zip(cfg: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder in cfg["dirs"]:
            for pattern in cfg.get("include", ["*.py"]):
                for path in sorted((ROOT / folder).glob(pattern)):
                    zf.write(path, path.name)
    return buf.getvalue()


def ensure_function(lam, cfg: dict, role_arn: str) -> str:
    name = cfg["name"]
    env = {"BUCKET": BUCKET, **cfg.get("env", {})}
    for secret in cfg.get("secrets", []):
        env[secret] = read_secret(secret)
    settings = dict(Role=role_arn, Handler=cfg["handler"], Runtime=RUNTIME,
                    Timeout=cfg["timeout"], MemorySize=cfg["memory"],
                    Description=cfg["description"], Environment={"Variables": env},
                    Layers=cfg.get("layers", []))
    code = build_zip(cfg)
    try:
        lam.get_function(FunctionName=name)
        lam.update_function_code(FunctionName=name, ZipFile=code)
        lam.get_waiter("function_updated_v2").wait(FunctionName=name)
        lam.update_function_configuration(FunctionName=name, **settings)
        action = "updated"
    except lam.exceptions.ResourceNotFoundException:
        for attempt in range(5):  # a fresh role may need a few seconds to propagate
            try:
                lam.create_function(FunctionName=name, Code={"ZipFile": code},
                                    Architectures=["x86_64"], **settings)
                break
            except lam.exceptions.InvalidParameterValueException as err:
                if "role" not in str(err).lower() or attempt == 4:
                    raise
                time.sleep(5)
        action = "created"
    lam.get_waiter("function_updated_v2").wait(FunctionName=name)
    arn = lam.get_function(FunctionName=name)["Configuration"]["FunctionArn"]
    print(f"lambda {name} {action} ({len(code)} bytes)")
    return arn


def ensure_schedule(events, lam, key: str, cfg: dict, fn_arn: str) -> None:
    """The main schedule plus optional extra ones that pass a fixed event.
    Functions without a schedule (triggered by another Lambda) are skipped."""
    if "schedule" not in cfg:
        return
    schedules = {"schedule": (cfg["schedule"], None), **cfg.get("extra_schedules", {})}
    for suffix, (expression, payload) in schedules.items():
        rule = f"swissenergy-{key}-{suffix}"
        rule_arn = events.put_rule(Name=rule, ScheduleExpression=expression, State="ENABLED",
                                   Description=f"Scheduled run of {cfg['name']}")["RuleArn"]
        target = {"Id": "lambda", "Arn": fn_arn}
        if payload is not None:
            target["Input"] = json.dumps(payload)
        events.put_targets(Rule=rule, Targets=[target])
        try:
            lam.add_permission(FunctionName=cfg["name"], StatementId=f"eventbridge-{suffix}",
                               Action="lambda:InvokeFunction", Principal="events.amazonaws.com",
                               SourceArn=rule_arn)
        except lam.exceptions.ResourceConflictException:
            pass  # permission already exists
        print(f"rule   {rule} {expression}" + (f" {json.dumps(payload)}" if payload else ""))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("functions", nargs="*", choices=[[], *FUNCTIONS], default=[])
    ap.add_argument("--no-schedules", action="store_true")
    args = ap.parse_args()
    selected = args.functions or list(FUNCTIONS)

    session = boto3.Session(region_name=REGION)
    iam, lam, events = session.client("iam"), session.client("lambda"), session.client("events")
    role_arns = {role: ensure_role(iam, role) for role in {FUNCTIONS[k]["role"] for k in selected}}
    for key in selected:
        cfg = FUNCTIONS[key]
        fn_arn = ensure_function(lam, cfg, role_arns[cfg["role"]])
        if not args.no_schedules:
            ensure_schedule(events, lam, key, cfg, fn_arn)


if __name__ == "__main__":
    main()
