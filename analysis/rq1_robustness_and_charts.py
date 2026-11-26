"""RQ1 robustness checks and report charts (Task 3.2 follow-up).

Builds on analysis/rq1_winter_premium_ols.py (same view, regressors and
model design) and re-estimates the national model on alternative samples
and targets:

    base             all complete weeks since 2015 (= main model)
    2020+            weeks since 2020-01-06 (scope the team discussed)
    excl. 2022       calendar year 2022 removed (2022 dummy dropped)
    excl. 2021-23    whole energy-crisis period removed
    vs DE / FR / IT  premium against one neighbour instead of their mean
    NW 13 lags       base model, Newey-West with 13 lags (~one quarter)

Outputs
    analysis/charts/rq1_*.png      report charts (committed)
    analysis/rq1_results.md        results summary (committed, regenerated)
    swissenergy.rq1_robustness     Athena table (s3://.../results/rq1_robustness/):
                                   one row per spec, driver and season with
                                   effect, SE, p, 95% CI, standardised effect,
                                   n, R² and incremental R² of the spec

Usage:
    python analysis/rq1_robustness_and_charts.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import statsmodels.api as sm  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rq1_winter_premium_ols as rq1  # noqa: E402
from athena_io import publish_table  # noqa: E402

HERE = Path(__file__).resolve().parent
CHARTS = HERE / "charts"
RESULTS_MD = HERE / "rq1_results.md"

# reference palette (dataviz skill): categorical slots 1 and 2, inks, grid
BLUE, ORANGE = "#257de0", "#f47230"
INK, INK_2, GRID, WINTER_BAND = "#191919", "#666666", "#e6e6e6", "#f2f2f2"

NATIONAL = rq1.MODELS["national"]
DRIVERS = NATIONAL + rq1.GAS
LABELS = {
    "snow_depth_anom_cm_totalch": "Snow depth anomaly (cm)",
    "precip_anom_mm_totalch": "Precipitation anomaly (mm/week)",
    "fill_end_anom_pp_totalch": "Reservoir fill anomaly (pp)",
    "gas_eu_usd_mmbtu": "European gas price (USD/mmbtu)",
}


# --------------------------------------------------------------------------
# estimation
# --------------------------------------------------------------------------
def fit(df: pd.DataFrame, target: str, nw_lags: int = 4) -> dict:
    """National model on ``df``: OLS with winter interactions, NW covariance."""
    data = df[["week_start", target, *DRIVERS, *rq1.CONTROLS]].dropna()
    X = data[rq1.CONTROLS + DRIVERS].copy()
    for col in DRIVERS:
        X[f"{col}_x_winter"] = X[col] * X["is_winter"]
    X = X.loc[:, X.std() > 0]  # e.g. is_2022 when 2022 is excluded
    X = sm.add_constant(X)
    y = data[target]
    res = sm.OLS(y, X).fit(cov_type="HAC", cov_kwds={"maxlags": nw_lags})
    out = {"n": int(res.nobs), "r2": res.rsquared,
           "first": data["week_start"].min().date(), "last": data["week_start"].max().date()}
    blocks = {"hydrology": NATIONAL, "gas": rq1.GAS}
    for name, cols in blocks.items():
        terms = cols + [f"{c}_x_winter" for c in cols]
        out[f"r2_{name}"] = res.rsquared - sm.OLS(y, X.drop(columns=terms)).fit().rsquared
    effects = {}
    for col in DRIVERS:
        sd = data[col].std()
        for season, expr in (("summer", f"{col} = 0"), ("winter", f"{col} + {col}_x_winter = 0")):
            t = res.t_test(expr)
            eff, se = float(np.squeeze(t.effect)), float(np.squeeze(t.sd))
            effects[(col, season)] = {"effect": eff, "se": se, "p": float(np.squeeze(t.pvalue)),
                                      "std_effect": eff * sd, "std_se": se * sd}
    out["effects"] = effects
    return out


def robustness(df: pd.DataFrame) -> dict[str, dict]:
    target = rq1.TARGET
    year = df["week_start"].dt.year
    specs = {
        "base": fit(df, target),
        "2020+": fit(df[df["week_start"] >= "2020-01-06"], target),
        "excl. 2022": fit(df[df["is_2022"] == 0], target),
        "excl. 2021-23": fit(df[~year.between(2021, 2023)], target),
        "vs DE": fit(df, "premium_vs_de_eur_mwh"),
        "vs FR": fit(df, "premium_vs_fr_eur_mwh"),
        "vs IT_NORD": fit(df, "premium_vs_it_nord_eur_mwh"),
        "NW 13 lags": fit(df, target, nw_lags=13),
    }
    return specs


# --------------------------------------------------------------------------
# charts
# --------------------------------------------------------------------------
def style(ax, title: str, subtitle: str | None = None, ylabel: str | None = None) -> None:
    ax.set_title(title, loc="left", fontsize=12, color=INK, pad=22 if subtitle else 8)
    if subtitle:
        ax.text(0, 1.02, subtitle, transform=ax.transAxes, fontsize=9, color=INK_2)
    if ylabel:
        ax.set_ylabel(ylabel, color=INK_2, fontsize=9)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color(GRID)
    ax.tick_params(colors=INK_2, labelsize=8)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)


def save(fig, name: str) -> None:
    fig.savefig(CHARTS / name, dpi=150, bbox_inches="tight", facecolor="white")
    plt.close(fig)


def chart_timeseries(df: pd.DataFrame) -> None:
    s = df.set_index("week_start")[rq1.TARGET]
    fig, ax = plt.subplots(figsize=(10, 4))
    for _, w in df[df["is_winter"] == 1].groupby("hydro_year"):
        ax.axvspan(w["week_start"].min(), w["week_start"].max() + pd.Timedelta(days=7),
                   color=WINTER_BAND, lw=0)
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.plot(s.index, s.values, color=BLUE, lw=1, alpha=0.45, label="Weekly premium")
    ax.plot(s.index, s.rolling(13, center=True, min_periods=7).mean(), color=BLUE, lw=2,
            label="13-week rolling mean")
    ax.set_ylim(np.nanpercentile(s, 0.5) - 5, np.nanpercentile(s, 99.5) + 5)
    style(ax, "Swiss premium over its neighbours",
          "CH day-ahead price minus mean of DE, FR, IT_NORD, EUR/MWh. Grey bands = winter (Oct-Mar). "
          "Extreme 2022 weeks clipped.", "EUR/MWh")
    ax.legend(frameon=False, fontsize=8, loc="upper left")
    save(fig, "rq1_premium_timeseries.png")


def chart_seasonal(df: pd.DataFrame) -> None:
    d = df.assign(month=df["month_start"].dt.month,
                  period=np.where(df["week_start"].dt.year <= 2020, "2015-2020", "2021-2026"))
    m = d.groupby(["period", "month"])[rq1.TARGET].mean().unstack(0)
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.axhline(0, color=INK_2, lw=0.8)
    for col, color in (("2015-2020", BLUE), ("2021-2026", ORANGE)):
        ax.plot(m.index, m[col], color=color, lw=2, marker="o", ms=5, label=col)
        ax.annotate(col, (12, m[col].iloc[-1]), xytext=(6, 0), textcoords="offset points",
                    fontsize=8, color=INK, va="center")
    ax.set_xticks(range(1, 13), ["Jan", "Feb", "Mar", "Apr", "May", "Jun",
                                 "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"])
    style(ax, "Seasonal pattern of the Swiss premium",
          "Mean weekly premium vs. neighbours by month, EUR/MWh", "EUR/MWh")
    ax.legend(frameon=False, fontsize=8, loc="upper center", ncol=2)
    save(fig, "rq1_premium_by_month.png")


def chart_fill_scatter(df: pd.DataFrame) -> None:
    d = df[(df["is_winter"] == 1)].dropna(subset=["fill_end_anom_pp_totalch", rq1.TARGET,
                                                 "gas_eu_usd_mmbtu"])
    high = d["gas_eu_usd_mmbtu"] >= d["gas_eu_usd_mmbtu"].median()
    fig, ax = plt.subplots(figsize=(7, 5))
    ax.axhline(0, color=INK_2, lw=0.8)
    ax.axvline(0, color=INK_2, lw=0.8)
    for mask, color, label in ((~high, BLUE, "Gas below median"), (high, ORANGE, "Gas at/above median")):
        x, y = d.loc[mask, "fill_end_anom_pp_totalch"], d.loc[mask, rq1.TARGET]
        ax.scatter(x, y, s=22, color=color, alpha=0.7, edgecolor="white", linewidth=0.8, label=label)
        b = np.polyfit(x, y, 1)
        xs = np.linspace(x.min(), x.max(), 50)
        ax.plot(xs, np.polyval(b, xs), color=color, lw=2)
    ax.set_ylim(np.percentile(d[rq1.TARGET], 1) - 5, np.percentile(d[rq1.TARGET], 99) + 5)
    ax.set_xlabel("Reservoir fill anomaly, TotalCH (pp vs. 2000-2020)", color=INK_2, fontsize=9)
    style(ax, "Emptier reservoirs, higher winter premium",
          "Winter weeks 2015-2026, premium vs. neighbours (EUR/MWh), simple fits per gas regime",
          "EUR/MWh")
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    save(fig, "rq1_fill_vs_premium.png")


def chart_effects(base: dict) -> None:
    fig, ax = plt.subplots(figsize=(8, 4))
    ax.axvline(0, color=INK_2, lw=0.8)
    for i, col in enumerate(DRIVERS):
        for season, color, dy in (("summer", BLUE, 0.15), ("winter", ORANGE, -0.15)):
            e = base["effects"][(col, season)]
            ax.errorbar(e["std_effect"], i + dy, xerr=1.96 * e["std_se"], fmt="o", ms=7,
                        color=color, ecolor=color, elinewidth=2, capsize=0,
                        label=season.capitalize() if i == 0 else None)
    ax.set_yticks(range(len(DRIVERS)), [LABELS[c] for c in DRIVERS])
    ax.invert_yaxis()
    ax.grid(axis="x", color=GRID, linewidth=0.8)
    style(ax, "What moves the premium: effect of a one-SD change",
          "National model, EUR/MWh per standard deviation of the driver, 95% CI (Newey-West, 4 lags)")
    ax.grid(axis="y", visible=False)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    save(fig, "rq1_effects.png")


def chart_robustness(specs: dict) -> None:
    drivers = ["fill_end_anom_pp_totalch", "snow_depth_anom_cm_totalch", "gas_eu_usd_mmbtu"]
    names = list(specs)
    fig, axes = plt.subplots(1, len(drivers), figsize=(12, 4), sharey=True)
    for ax, col in zip(axes, drivers):
        ax.axvline(0, color=INK_2, lw=0.8)
        for i, name in enumerate(names):
            e = specs[name]["effects"][(col, "winter")]
            ax.errorbar(e["std_effect"], i, xerr=1.96 * e["std_se"], fmt="o", ms=6,
                        color=ORANGE, ecolor=ORANGE, elinewidth=2, capsize=0)
        ax.set_yticks(range(len(names)), names)
        style(ax, LABELS[col].split(" (")[0])
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", color=GRID, linewidth=0.8)
    axes[0].invert_yaxis()
    fig.suptitle("Hydrology effects hold in every specification; the gas effect depends on the "
                 "neighbour (winter, EUR/MWh per SD, 95% CI)", x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    save(fig, "rq1_robustness.png")


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------
def results_md(specs: dict) -> str:
    b = specs["base"]
    lines = [
        "# RQ1 results: Swiss winter premium vs. hydrology and gas", "",
        "Generated by `analysis/rq1_robustness_and_charts.py` from Athena view "
        "`swissenergy.v_weekly_wide`. Do not edit by hand; rerun the script.", "",
        f"Target: weekly Swiss premium over the mean of DE, FR and IT_NORD (EUR/MWh). "
        f"National model (TotalCH anomalies), OLS with winter (Oct-Mar) interactions, controls "
        f"temperature anomaly, load, winter and 2022 dummies, Newey-West SE (4 lags). "
        f"Weeks {b['first']} .. {b['last']}, n = {b['n']}, R² = {b['r2']:.2f}.", "",
        "## Winter effects (base model)", "",
        "| Driver | Effect per unit | per 1 SD (EUR/MWh) | p |", "|---|---:|---:|---:|",
    ]
    for col in DRIVERS:
        e = b["effects"][(col, "winter")]
        lines.append(f"| {LABELS[col]} | {e['effect']:+.3f} | {e['std_effect']:+.2f} | {e['p']:.4f} |")
    lines += ["", "## Robustness (winter effects per 1 SD, EUR/MWh; p in brackets)", "",
              "| Specification | n | R² | Incr. R² hydro | Incr. R² gas | Fill | Snow | Gas |",
              "|---|---:|---:|---:|---:|---:|---:|---:|"]
    for name, s in specs.items():
        cells = []
        for col in ("fill_end_anom_pp_totalch", "snow_depth_anom_cm_totalch", "gas_eu_usd_mmbtu"):
            e = s["effects"][(col, "winter")]
            cells.append(f"{e['std_effect']:+.2f} ({e['p']:.3f})")
        lines.append(f"| {name} | {s['n']} | {s['r2']:.2f} | {s['r2_hydrology']:.3f} | "
                     f"{s['r2_gas']:.3f} | " + " | ".join(cells) + " |")
    lines += ["", "## Charts", "",
              "* `charts/rq1_premium_timeseries.png` weekly premium since 2015",
              "* `charts/rq1_premium_by_month.png` seasonal pattern, 2015-2020 vs. 2021-2026",
              "* `charts/rq1_fill_vs_premium.png` winter premium vs. reservoir fill anomaly",
              "* `charts/rq1_effects.png` summer vs. winter effects per driver",
              "* `charts/rq1_robustness.png` winter effects across specifications", "",
              "## Caveats", "",
              "* The reservoir fill of a week is its end-of-week stock, so the running "
              "week drops out of the complete-case sample until SFOE publishes it.",
              "* Associations, not causal effects: hydrology, gas and the premium share "
              "common drivers (e.g. the 2021-2023 crisis, French nuclear availability).",
              "* Regional anomalies are strongly correlated with each other; see "
              "`rq1_winter_premium_ols.py` (regional model) for that split.", ""]
    return "\n".join(lines)


def robustness_table(specs: dict) -> pd.DataFrame:
    rows = []
    for spec, s in specs.items():
        for (driver, season), e in s["effects"].items():
            rows.append({"spec": spec, "n": s["n"], "r2": s["r2"],
                         "r2_hydrology": s["r2_hydrology"], "r2_gas": s["r2_gas"],
                         "first_week": s["first"], "last_week": s["last"],
                         "driver": driver, "driver_label": LABELS[driver], "season": season,
                         "effect": e["effect"], "se_nw": e["se"], "p_nw": e["p"],
                         "ci_low": e["effect"] - rq1.Z95 * e["se"],
                         "ci_high": e["effect"] + rq1.Z95 * e["se"],
                         "std_effect": e["std_effect"], "std_se": e["std_se"]})
    return pd.DataFrame(rows)


def main() -> int:
    CHARTS.mkdir(exist_ok=True)
    df = rq1.load()
    specs = robustness(df)
    chart_timeseries(df)
    chart_seasonal(df)
    chart_fill_scatter(df)
    chart_effects(specs["base"])
    chart_robustness(specs)
    text = results_md(specs)
    RESULTS_MD.write_text(text, encoding="utf-8")
    print(text)
    publish_table(robustness_table(specs), "rq1_robustness",
                  "RQ1 robustness specs, national model (rq1_robustness_and_charts.py)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
