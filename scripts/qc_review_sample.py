"""RQ4: precision of the automated QC checks on 200 manually reviewed flags.

Step 1 (sample): draw a stratified random sample of 200 flagged values from
Silver (MeteoSwiss 80, SLF 60, ENTSO-E 60; within a table split evenly over
the checks that occur: range, step, persistence) and write a review sheet with
the neighbouring values of the same series as context:

    python scripts/qc_review_sample.py sample      # -> docs/qc_review/qc_review_sample.csv

Step 2 (review, by hand): open the CSV (Excel/LibreOffice) and fill `verdict`
per row with one of
    error        the value is wrong (sensor fault, impossible, data glitch)
    valid        the value is real (flag is a false alarm)
    unsure       cannot tell from the context
plus `reviewer` (initials) and an optional `note`. Split the rows between
reviewers; keep the CSV comma-separated and UTF-8.

Step 3 (score):

    python scripts/qc_review_sample.py score       # -> docs/qc_review/qc_review_results.md

Precision = error / (error + valid) per table and check, with a 95 % Wilson
interval; `unsure` rows are reported but excluded from precision.
The candidate pool comes from Athena's unseeded rand(), so a new `sample`
run gives a different sheet; the script refuses to overwrite a sheet that
already has verdicts.
"""

from __future__ import annotations

import argparse
import math
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "analysis"))
from athena_io import read_sql  # noqa: E402

OUT_DIR = ROOT / "docs" / "qc_review"
SHEET = OUT_DIR / "qc_review_sample.csv"
REPORT = OUT_DIR / "qc_review_results.md"
SEED = 20261203
CHECKS = ["range", "step", "persistence"]

# table -> sample size, series key columns, time column, value columns (wide) or value column (narrow)
TABLES = {
    "meteoswiss_daily": {"n": 80, "key": ["collection", "station_abbr"], "time": "date",
                         "values": ["temp_mean_c", "temp_max_c", "temp_min_c", "precip_mm",
                                    "snow_depth_cm", "global_radiation_wm2", "sunshine_min",
                                    "rel_humidity_pct"]},
    "slf_snow_daily": {"n": 60, "key": ["network", "station_code"], "time": "date",
                       "values": ["hs_cm", "hn_1d_cm", "hnw_1d_mm"]},
    "entsoe_prices": {"n": 15, "key": ["zone", "sequence", "resolution"], "time": "timestamp_utc",
                      "value": "price_eur_mwh"},
    "entsoe_load": {"n": 15, "key": ["zone", "resolution"], "time": "timestamp_utc", "value": "load_mw"},
    "entsoe_generation": {"n": 30, "key": ["zone", "psr_type", "direction", "resolution"],
                          "time": "timestamp_utc", "value": "generation_mw"},
}
CONTEXT = 3  # neighbouring rows on each side


def candidates(table: str, cfg: dict) -> pd.DataFrame:
    """Flagged (not only missing) rows, random order, exploded to one row per column x check."""
    cols = cfg["key"] + [cfg["time"]]
    if "values" in cfg:
        sql = (f"SELECT {', '.join(cols + cfg['values'])}, qc_detail FROM swissenergy.{table} "
               "WHERE (qc_flag_range OR qc_flag_step OR qc_flag_persistence) ORDER BY rand() LIMIT 4000")
        df = read_sql(sql)
        df = df.assign(item=df["qc_detail"].str.split(";")).explode("item").dropna(subset=["item"])
        df[["column", "check"]] = df["item"].str.split(":", n=1, expand=True)
        df = df[df["column"].isin(cfg["values"]) & df["check"].isin(CHECKS)]
        df["value"] = [row[c] if c in df.columns else np.nan for c, (_, row) in zip(df["column"], df.iterrows())]
    else:
        flags = ", ".join(f"qc_flag_{c}" for c in CHECKS)
        sql = (f"SELECT {', '.join(cols)}, {cfg['value']} AS value, duration_minutes, {flags} "
               f"FROM swissenergy.{table} WHERE (qc_flag_range OR qc_flag_step OR qc_flag_persistence) "
               "ORDER BY rand() LIMIT 4000")
        df = read_sql(sql)
        df = df.melt(id_vars=[c for c in df.columns if not c.startswith("qc_flag_")],
                     value_vars=[f"qc_flag_{c}" for c in CHECKS], var_name="check", value_name="flag")
        df = df[df["flag"]].drop(columns="flag")
        df["check"] = df["check"].str.removeprefix("qc_flag_")
        df["column"] = cfg["value"]
    df["table"] = table
    return df


def stratified(df: pd.DataFrame, n: int, rng: np.random.Generator) -> pd.DataFrame:
    checks = [c for c in CHECKS if (df["check"] == c).any()]
    base, extra = divmod(n, len(checks))
    parts, left = [], 0
    for i, c in enumerate(checks):
        pool = df[df["check"] == c]
        want = base + (1 if i < extra else 0) + left
        take = min(want, len(pool))
        left = want - take
        parts.append(pool.sample(n=take, random_state=int(rng.integers(1 << 31))))
    return pd.concat(parts)


def series_label(row: pd.Series, key: list[str]) -> str:
    return " / ".join(str(row[k]) for k in key)


def add_context(sample: pd.DataFrame, table: str, cfg: dict) -> pd.DataFrame:
    key, tcol = cfg["key"], cfg["time"]
    daily = tcol == "date"
    clauses = []
    for _, r in sample.iterrows():
        t = pd.Timestamp(r[tcol])
        step = pd.Timedelta(days=1) if daily else pd.Timedelta(minutes=int(r.get("duration_minutes", 60)))
        lo, hi = t - CONTEXT * step, t + CONTEXT * step
        lit = (lambda x: f"DATE '{x:%Y-%m-%d}'") if daily else (lambda x: f"TIMESTAMP '{x:%Y-%m-%d %H:%M:%S}'")
        cond = " AND ".join(f"{k} = {v if isinstance(v, (int, np.integer)) else repr(str(v))}"
                            for k, v in ((k, r[k]) for k in key))
        clauses.append(f"({cond} AND {tcol} BETWEEN {lit(lo)} AND {lit(hi)})")
    value_cols = cfg.get("values", [cfg.get("value")])
    ctx = read_sql(f"SELECT {', '.join(key + [tcol] + value_cols)} FROM swissenergy.{table} "
                   f"WHERE {' OR '.join(clauses)}")
    out = []
    times = pd.to_datetime(ctx[tcol])
    for _, r in sample.iterrows():
        t = pd.Timestamp(r[tcol])
        step = pd.Timedelta(days=1) if daily else pd.Timedelta(minutes=int(r.get("duration_minutes", 60)))
        m = np.logical_and.reduce([ctx[k].astype(str) == str(r[k]) for k in key])
        m &= (times >= t - CONTEXT * step) & (times <= t + CONTEXT * step)  # only this row's window
        s = ctx[m].sort_values(tcol)
        fmt = "%m-%d" if daily else "%m-%d %H:%M"
        text = "  ".join((f"[{pd.Timestamp(x):{fmt}} {v}]" if pd.Timestamp(x) == t else f"{pd.Timestamp(x):{fmt}} {v}")
                         for x, v in zip(s[tcol], s[r["column"]]))
        out.append(text)
    return sample.assign(context=out)


def make_sample() -> pd.DataFrame:
    rng = np.random.default_rng(SEED)
    sheets = []
    for table, cfg in TABLES.items():
        cand = candidates(table, cfg)
        smp = stratified(cand, cfg["n"], rng)
        smp = add_context(smp, table, cfg)
        smp["series"] = [series_label(r, cfg["key"]) for _, r in smp.iterrows()]
        smp["time"] = pd.to_datetime(smp[cfg["time"]]).dt.strftime("%Y-%m-%d" if cfg["time"] == "date" else "%Y-%m-%d %H:%M")
        sheets.append(smp[["table", "series", "time", "column", "check", "value", "context"]])
        print(f"{table}: {len(smp)} of {len(cand)} candidate flags")
    sheet = pd.concat(sheets, ignore_index=True)
    sheet = sheet.sample(frac=1, random_state=SEED).reset_index(drop=True)  # mix tables for reviewers
    sheet.insert(0, "review_id", np.arange(1, len(sheet) + 1))
    sheet["verdict"], sheet["reviewer"], sheet["note"] = "", "", ""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    sheet.to_csv(SHEET, index=False, encoding="utf-8")
    print(f"wrote {SHEET} ({len(sheet)} rows)")
    return sheet


def wilson(k: int, n: int) -> tuple[float, float]:
    if n == 0:
        return float("nan"), float("nan")
    z, p = 1.96, k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return max(0.0, c - h), min(1.0, c + h)  # clamp float noise (avoids "-0%")


def weighted(done: pd.DataFrame) -> list[str]:
    """Precision for the whole lake: the sample has fixed sizes per table x check, so each
    stratum's precision is weighted by its real number of flags in Silver (Athena).
    Normal-approximation 95 % interval of a stratified estimate, with Agresti-Coull
    shares in the variance so strata at 0 % or 100 % still count as uncertain."""
    sql = " UNION ALL ".join(
        f"SELECT '{t}' AS tbl, count_if(qc_flag_range) AS range, count_if(qc_flag_step) AS step, "
        f"count_if(qc_flag_persistence) AS persistence FROM swissenergy.{t}" for t in TABLES)
    try:
        counts = read_sql(sql).set_index("tbl")
    except Exception as e:  # no SSO session: keep the sample table, skip the weighting
        return ["", f"Lake-weighted precision skipped (Athena not reachable: {str(e)[:80]})."]
    rows = []
    for (t, c), g in done.groupby(["table", "check"]):
        e, v = (g["verdict"] == "error").sum(), (g["verdict"] == "valid").sum()
        if e + v:
            rows.append({"check": c, "N": int(counts.loc[t, c]), "n": e + v, "p": e / (e + v),
                         "p_var": (e + 2) / (e + v + 4)})  # Agresti-Coull: no zero variance at 0 % / 100 %
    w = pd.DataFrame(rows)
    out = ["", "## Precision for the whole lake (weighted by the number of flags per table x check)", "",
           "| Group | Flags in Silver | Precision | 95 % interval |", "|---|---:|---:|---|"]
    for name, g in [("All", w)] + [(f"check: {c}", w[w["check"] == c]) for c in CHECKS]:
        share = g["N"] / g["N"].sum()
        p = (share * g["p"]).sum()
        se = math.sqrt((share ** 2 * g["p_var"] * (1 - g["p_var"]) / (g["n"] + 4)).sum())
        out.append(f"| {name} | {g['N'].sum():,} | {p:.0%} | "
                   f"{max(0.0, p - 1.96 * se):.0%}-{min(1.0, p + 1.96 * se):.0%} |")
    return out


def score() -> str:
    s = pd.read_csv(SHEET, dtype=str).fillna("")
    s["verdict"] = s["verdict"].str.strip().str.lower()
    bad = s[~s["verdict"].isin(["error", "valid", "unsure", ""])]
    if len(bad):
        raise SystemExit(f"unknown verdicts in rows {bad['review_id'].tolist()}: use error / valid / unsure")
    done = s[s["verdict"] != ""]
    L = ["# RQ4: precision of the QC checks on manually reviewed flags", "",
         f"{len(done)} of {len(s)} sampled flags reviewed (`docs/qc_review/qc_review_sample.csv`). "
         "Precision = error / (error + valid); `unsure` excluded. 95 % Wilson interval.", "",
         "| Group | Reviewed | Error | Valid | Unsure | Precision | 95 % interval |", "|---|---:|---:|---:|---:|---:|---|"]
    groups = [("All", done)]
    groups += [(f"check: {c}", done[done["check"] == c]) for c in CHECKS]
    groups += [(f"table: {t}", done[done["table"] == t]) for t in TABLES]
    groups += [(f"{t} / {c}", g) for (t, c), g in done.groupby(["table", "check"])]
    for name, g in groups:
        e, v, u = (g["verdict"] == "error").sum(), (g["verdict"] == "valid").sum(), (g["verdict"] == "unsure").sum()
        lo, hi = wilson(e, e + v)
        prec = f"{e / (e + v):.0%}" if e + v else "n/a"
        L.append(f"| {name} | {len(g)} | {e} | {v} | {u} | {prec} | "
                 + (f"{lo:.0%}-{hi:.0%}" if e + v else "n/a") + " |")
    L += weighted(done)
    text = "\n".join(L) + "\n"
    REPORT.write_text(text, encoding="utf-8")
    return text


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["sample", "score"])
    args = ap.parse_args()
    if args.step == "sample":
        if SHEET.exists() and (pd.read_csv(SHEET, dtype=str)["verdict"].fillna("") != "").any():
            raise SystemExit(f"{SHEET} already has verdicts; move it away before resampling")
        make_sample()
    else:
        print(score())
    return 0


if __name__ == "__main__":
    sys.exit(main())
