"""Build (or rebuild) the Gold layer locally, without the Lambda.

Runs the same code as the swissenergy-silver-to-gold Lambda
(transformations/silver_to_gold.py): every statement of
transformations/silver_to_gold.sql in Athena, then the verification checks.
Useful while changing the SQL; in production the Lambda runs automatically
after every Silver run that wrote rows.

Credentials come from the default boto3 chain: locally the SSO profile
(``aws sso login``), in CI environment variables.

Usage:
    python scripts/build_gold.py              # rebuild all Gold tables + checks
    python scripts/build_gold.py --check-only # checks only
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "transformations"))
import silver_to_gold  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check-only", action="store_true")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(message)s", force=True)
    for noisy in ("botocore", "boto3", "urllib3"):
        logging.getLogger(noisy).setLevel(logging.WARNING)
    try:
        silver_to_gold.lambda_handler({"check_only": args.check_only}, None)
    except RuntimeError as err:
        logging.error("%s", err)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
