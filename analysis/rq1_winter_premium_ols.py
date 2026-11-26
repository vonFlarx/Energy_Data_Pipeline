"""RQ1: how much of the Swiss winter price premium is explained by hydrology
versus gas prices? (Task 3.2)

Data: Athena view ``swissenergy.v_weekly_wide`` (complete weeks since
2015-01-05, built from Gold).

Target
    premium_vs_neighbours_eur_mwh  CH day-ahead price minus the mean of DE,
                                   FR and IT_NORD (duration-weighted weekly means)
Sample
    all weeks (not only winter), complete cases. Winter (Oct-Mar,
    gold_dim_week.is_winter) enters as a dummy and as interactions with every
    hydrology and gas variable, so each driver has a summer effect (main
    term) and a winter effect (main + interaction).
Models (estimated separately, never mixed)
    national  hydrology = TotalCH anomalies
    regional  hydrology = anomalies of Wallis, Graubuenden, Tessin, UebrigCH
Regressors
    hydrology  snow depth anomaly (cm), precipitation anomaly (mm/week),
               reservoir fill anomaly (pp vs. 2000-2020)
    gas        World Bank "Natural gas, Europe" (TTF, USD/mmbtu)
    controls   temperature anomaly (TotalCH, °C), mean CH load (GW),
               winter dummy, 2022 dummy (Thursday of the week in 2022)
Inference
    OLS, White (HC1) and Newey-West (HAC) standard errors; NW lags 4
    (main) and 13 (robustness, ~one quarter). Joint Wald tests per block
    (hydrology, gas) use the NW covariance.
Explained variance
    incremental R² of a block = R²(full) - R²(full without the block),
    in summer and winter terms together.

Outputs (analysis/output/, git-ignored, rebuilt on every run)
    rq1_<model>_coefficients.csv   coefficient, SE and p (White, NW4, NW13)
    rq1_<model>_effects.csv        summer and winter effect per driver (NW4)
    rq1_summary.md                 fit, block tests, incremental R², effects

Athena tables (s3://swissenergy-dl-353400075932/results/<table>/, rebuilt
on every run, for Tableau or other BI tools; see athena_io.publish_table)
    swissenergy.rq1_coefficients   model, term, coef, SE and p (White, NW4, NW13)
    swissenergy.rq1_effects        model, driver, season, effect, SE, p, 95% CI
    swissenergy.rq1_model_fit      model, n, R², sample, per block: terms,
                                   incremental R², Wald, p
    swissenergy.rq1_weekly_fit     model, week, actual and fitted premium,
                                   residual, winter flag

Usage:
    python analysis/rq1_winter_premium_ols.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd
import statsmodels.api as sm

sys.path.insert(0, str(Path(__file__).resolve().parent))
from athena_io import publish_table, read_sql  # noqa: E402

OUT = Path(__file__).resolve().parent / "output"
TARGET = "premium_vs_neighbours_eur_mwh"
NW_LAGS = (4, 13)
Z95 = 1.959964
REGIONS = ["wallis", "graubuenden", "tessin", "uebrigch"]
HYDRO_VARS = ["snow_depth_anom_cm", "precip_anom_mm", "fill_end_anom_pp"]
GAS = ["gas_eu_usd_mmbtu"]
CONTROLS = ["temp_anom_c_totalch", "load_mean_gw", "is_winter", "is_2022"]
MODELS = {
    "national": [f"{v}_totalch" for v in HYDRO_VARS],
    "regional": [f"{v}_{r}" for v in HYDRO_VARS for r in REGIONS],
}


def load() -> pd.DataFrame:
    df = read_sql("SELECT * FROM swissenergy.v_weekly_wide ORDER BY week_start")
    df["load_mean_gw"] = df["load_mean_mw"] / 1000
    for col in ("is_winter", "is_2022"):
        df[col] = df[col].astype(float)
    return df


def design(df: pd.DataFrame, hydro: list[str]) -> tuple[pd.Series, pd.DataFrame, dict]:
    """Target, regressors and the column names of each block."""
    drivers = hydro + GAS
    data = df[["week_start", TARGET, *drivers, *CONTROLS]].dropna().sort_values("week_start")
    X = data[CONTROLS + drivers].copy()
    for col in drivers:
        X[f"{col}_x_winter"] = X[col] * X["is_winter"]
    X = sm.add_constant(X)
    blocks = {"hydrology": hydro + [f"{c}_x_winter" for c in hydro],
              "gas": GAS + [f"{c}_x_winter" for c in GAS]}
    return data[TARGET], X, blocks | {"drivers": drivers, "weeks": data["week_start"]}


def block_test(fit, X: pd.DataFrame, cols: list[str]) -> tuple[float, float]:
    """Joint Wald test that all coefficients in ``cols`` are 0 (fit's covariance)."""
    R = np.zeros((len(cols), X.shape[1]))
    for i, c in enumerate(cols):
        R[i, X.columns.get_loc(c)] = 1
    test = fit.wald_test(R, scalar=True)
    return float(test.statistic), float(test.pvalue)


def run_model(name: str, df: pd.DataFrame, hydro: list[str]) -> dict:
    y, X, info = design(df, hydro)
    fits = {"white": sm.OLS(y, X).fit(cov_type="HC1")}
    for lags in NW_LAGS:
        fits[f"nw{lags}"] = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    main = fits[f"nw{NW_LAGS[0]}"]

    coef = pd.DataFrame({"coef": main.params})
    for key, fit in fits.items():
        coef[f"se_{key}"] = fit.bse
        coef[f"p_{key}"] = fit.pvalues
    coef.index.name = "term"

    # summer effect = main term, winter effect = main + interaction (NW covariance)
    effects = []
    for col in info["drivers"]:
        for season, expr in (("summer", f"{col} = 0"), ("winter", f"{col} + {col}_x_winter = 0")):
            t = main.t_test(expr)
            effects.append({"driver": col, "season": season, "effect": float(np.squeeze(t.effect)),
                            "se_nw": float(np.squeeze(t.sd)), "p_nw": float(np.squeeze(t.pvalue))})
    effects = pd.DataFrame(effects)
    effects["ci_low"] = effects["effect"] - Z95 * effects["se_nw"]
    effects["ci_high"] = effects["effect"] + Z95 * effects["se_nw"]

    r2_full = main.rsquared
    blocks = {}
    for block in ("hydrology", "gas"):
        reduced = sm.OLS(y, X.drop(columns=info[block])).fit()
        stat, p = block_test(main, X, info[block])
        blocks[block] = {"incremental_r2": r2_full - reduced.rsquared, "wald": stat, "p_nw": p,
                         "terms": len(info[block])}

    coef.to_csv(OUT / f"rq1_{name}_coefficients.csv")
    effects.to_csv(OUT / f"rq1_{name}_effects.csv", index=False)
    weekly = pd.DataFrame({"week_start": info["weeks"], "actual": y, "fitted": main.fittedvalues,
                           "residual": main.resid, "is_winter": X["is_winter"].astype(bool)})
    return {"name": name, "n": int(main.nobs), "r2": r2_full, "r2_adj": main.rsquared_adj,
            "first": info["weeks"].min().date(), "last": info["weeks"].max().date(),
            "blocks": blocks, "effects": effects, "coef": coef, "weekly": weekly}


def publish(results: list[dict]) -> None:
    """Long (tidy) tables, one per result type, ``model`` as first column."""
    def stack(key: str, **kw) -> pd.DataFrame:
        return pd.concat([r[key].reset_index(**kw).assign(model=r["name"]) for r in results])

    def first_model(df: pd.DataFrame) -> pd.DataFrame:
        return df[["model", *[c for c in df.columns if c != "model"]]]

    fit = pd.DataFrame([{"model": r["name"], "n": r["n"], "r2": r["r2"], "r2_adj": r["r2_adj"],
                         "first_week": r["first"], "last_week": r["last"], "block": block,
                         "terms": b["terms"], "incremental_r2": b["incremental_r2"],
                         "wald_nw": b["wald"], "p_nw": b["p_nw"]}
                        for r in results for block, b in r["blocks"].items()])
    publish_table(first_model(stack("coef")), "rq1_coefficients",
                  "RQ1 OLS coefficients (rq1_winter_premium_ols.py)")
    publish_table(first_model(stack("effects", drop=True)), "rq1_effects",
                  "RQ1 summer and winter effect per driver, NW4 (rq1_winter_premium_ols.py)")
    publish_table(fit, "rq1_model_fit", "RQ1 fit and block tests (rq1_winter_premium_ols.py)")
    publish_table(first_model(stack("weekly", drop=True)), "rq1_weekly_fit",
                  "RQ1 actual vs fitted premium per week (rq1_winter_premium_ols.py)")


def summary_md(results: list[dict]) -> str:
    lines = ["# RQ1: Swiss winter premium vs. hydrology and gas", "",
             f"Target `{TARGET}` (EUR/MWh), all complete weeks with all regressors, "
             f"winter (Oct-Mar) interactions, 2022 dummy. Newey-West lags {NW_LAGS[0]} "
             f"(robustness {NW_LAGS[1]}). Generated by `analysis/rq1_winter_premium_ols.py`.", ""]
    for r in results:
        lines += [f"## Model: {r['name']}", "",
                  f"Weeks {r['first']} .. {r['last']}, n = {r['n']}, "
                  f"R² = {r['r2']:.3f}, adj. R² = {r['r2_adj']:.3f}", "",
                  "| Block | Terms | Incremental R² | Wald (NW) | p (NW) |", "|---|---:|---:|---:|---:|"]
        for block, b in r["blocks"].items():
            lines.append(f"| {block} | {b['terms']} | {b['incremental_r2']:.3f} | "
                         f"{b['wald']:.2f} | {b['p_nw']:.4f} |")
        lines += ["", "| Driver | Season | Effect | SE (NW) | p (NW) |", "|---|---|---:|---:|---:|"]
        for e in r["effects"].itertuples():
            lines.append(f"| {e.driver} | {e.season} | {e.effect:.3f} | {e.se_nw:.3f} | {e.p_nw:.4f} |")
        c = r["coef"]
        lines += ["", "Controls (coef, p NW): " + ", ".join(
            f"{t} {c.loc[t, 'coef']:.2f} ({c.loc[t, f'p_nw{NW_LAGS[0]}']:.3f})"
            for t in ["const", *CONTROLS]), ""]
    return "\n".join(lines)


def main() -> int:
    OUT.mkdir(exist_ok=True)
    df = load()
    print(f"v_weekly_wide: {len(df)} weeks {df['week_start'].min().date()} .. {df['week_start'].max().date()}")
    results = [run_model(name, df, hydro) for name, hydro in MODELS.items()]
    text = summary_md(results)
    (OUT / "rq1_summary.md").write_text(text, encoding="utf-8")
    print(text)
    publish(results)
    return 0


if __name__ == "__main__":
    sys.exit(main())
