"""RQ2: can early weather and snow anomalies forecast Swiss reservoir levels?
(Task 3.3)

Data: Athena view ``swissenergy.v_rq2_reservoir`` (one row per week and
SFOE region, built from Gold).

Target
    reservoir fill anomaly h weeks ahead (pp vs. the 2000-2020 mean of the
    same ISO week); a forecast of the fill level itself is anomaly +
    climatology, so both have the same errors.
Horizons
    h = 4, 13 and 26 weeks (one month, one quarter, half a year)
Models (separately per region and horizon, OLS)
    climatology   anomaly forecast 0 (the "normal year" line)
    persistence   today's anomaly persists unchanged
    reservoir     today's anomaly only, fitted (damped persistence, AR(1)-like)
    weather       reservoir + snow, precipitation and temperature anomalies,
                  snow interacted with the season (sin/cos of the ISO week),
                  because snow matters for the spring melt, not in autumn
Features at week t (all known at t, nothing from the future)
    fill_anom          fill anomaly at the end of week t
    snow_anom_4w       snow depth anomaly, mean of weeks t-3..t
    precip_anom_13w    precipitation anomaly, sum of weeks t-12..t
    temp_anom_4w       temperature anomaly, mean of weeks t-3..t
Split (by the week of the forecast target)
    train 2015-2023, test 2024-2026 (project plan); robustness: train 2000-2023
Metrics on the test period
    MAE and RMSE (pp of fill), skill = 1 - MAE(model) / MAE(reference)

Outputs
    analysis/rq2_results.md               results summary (committed, regenerated)
    analysis/charts/rq2_*.png             report charts (committed)
    analysis/output/rq2_predictions.csv   test-period forecasts per model,
                                          region and horizon (git-ignored,
                                          input for the dashboard export)

Usage:
    python analysis/rq2_reservoir_forecast.py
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
from athena_io import read_sql  # noqa: E402

HERE = Path(__file__).resolve().parent
CHARTS, OUT = HERE / "charts", HERE / "output"
RESULTS_MD = HERE / "rq2_results.md"

REGIONS = ["TotalCH", "Wallis", "Graubuenden", "Tessin", "UebrigCH"]
HORIZONS = [4, 13, 26]
TEST_START = pd.Timestamp("2024-01-01")
TRAIN = {"2015-2023": pd.Timestamp("2015-01-01"), "2000-2023": pd.Timestamp("2000-01-01")}
MAIN_TRAIN = "2015-2023"
WEATHER = ["snow_anom_4w", "precip_anom_13w", "temp_anom_4w",
           "snow_x_sin", "snow_x_cos", "season_sin", "season_cos"]
FEATURES = {"reservoir": ["fill_anom"], "weather": ["fill_anom", *WEATHER]}
MODELS = ["climatology", "persistence", "reservoir", "weather"]

# reference palette (dataviz skill): categorical slots 1-3, neutral, inks
COLORS = {"actual": "#191919", "weather": "#f47230", "reservoir": "#257de0",
          "persistence": "#00b894", "climatology": "#9c9c9c"}
INK, INK_2, GRID = "#191919", "#666666", "#e6e6e6"
LABEL = {"climatology": "Climatology (normal year)", "persistence": "Persistence",
         "reservoir": "Reservoir only", "weather": "Reservoir + weather",
         "actual": "Actual"}


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------
def load() -> pd.DataFrame:
    df = read_sql("SELECT week_start, region, iso_week, fill_end_pct, fill_end_anom_pp, "
                  "snow_depth_anom_cm, precip_anom_mm, temp_anom_c "
                  "FROM swissenergy.v_rq2_reservoir WHERE week_start >= DATE '2000-01-03'")
    frames = []
    for region, g in df.groupby("region"):
        g = g.sort_values("week_start").reset_index(drop=True)
        f = pd.DataFrame({"week_start": g["week_start"], "region": region})
        f["fill_pct"] = g["fill_end_pct"]
        f["fill_anom"] = g["fill_end_anom_pp"]
        f["clim_pct"] = g["fill_end_pct"] - g["fill_end_anom_pp"]
        f["snow_anom_4w"] = g["snow_depth_anom_cm"].rolling(4, min_periods=3).mean()
        f["precip_anom_13w"] = g["precip_anom_mm"].rolling(13, min_periods=10).mean() * 13
        f["temp_anom_4w"] = g["temp_anom_c"].rolling(4, min_periods=3).mean()
        angle = 2 * np.pi * g["iso_week"].clip(upper=52) / 52
        f["season_sin"], f["season_cos"] = np.sin(angle), np.cos(angle)
        f["snow_x_sin"] = f["snow_anom_4w"] * f["season_sin"]
        f["snow_x_cos"] = f["snow_anom_4w"] * f["season_cos"]
        for h in HORIZONS:
            f[f"target_week_{h}"] = f["week_start"] + pd.Timedelta(weeks=h)
            f[f"target_anom_{h}"] = f["fill_anom"].shift(-h)
            f[f"target_pct_{h}"] = f["fill_pct"].shift(-h)
            f[f"target_clim_{h}"] = f["clim_pct"].shift(-h)
        frames.append(f)
    return pd.concat(frames, ignore_index=True)


# --------------------------------------------------------------------------
# models
# --------------------------------------------------------------------------
def forecast(df: pd.DataFrame, region: str, h: int, train_from: pd.Timestamp):
    """Fit the OLS models on the training window; return test forecasts and fits."""
    g = df[df["region"] == region]
    target = f"target_anom_{h}"
    cols = ["week_start", f"target_week_{h}", target, f"target_pct_{h}", f"target_clim_{h}",
            *FEATURES["weather"]]
    g = g[cols].dropna()
    tw = g[f"target_week_{h}"]
    train = g[(tw >= train_from) & (tw < TEST_START)]
    test = g[tw >= TEST_START]
    pred = pd.DataFrame({"region": region, "horizon_weeks": h,
                         "issued_week": test["week_start"], "target_week": test[f"target_week_{h}"],
                         "actual_pct": test[f"target_pct_{h}"],
                         "climatology_pct": test[f"target_clim_{h}"]})
    pred["persistence_pct"] = test[f"target_clim_{h}"] + test["fill_anom"]
    fits = {}
    for name, feats in FEATURES.items():
        X = sm.add_constant(train[feats])
        # overlapping targets: HAC standard errors with h lags
        fit = sm.OLS(train[target], X).fit(cov_type="HAC", cov_kwds={"maxlags": h})
        fits[name] = fit
        pred[f"{name}_pct"] = test[f"target_clim_{h}"] + fit.predict(sm.add_constant(test[feats]))
    for m in MODELS:  # a reservoir cannot be below 0 % or above 100 %
        pred[f"{m}_pct"] = pred[f"{m}_pct"].clip(0, 100)
    return pred, fits, len(train)


def metrics(pred: pd.DataFrame) -> dict:
    out = {}
    for m in MODELS:
        err = pred[f"{m}_pct"] - pred["actual_pct"]
        out[m] = {"mae": err.abs().mean(), "rmse": np.sqrt((err ** 2).mean())}
    return out


def run(df: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, dict]:
    rows, preds, fits = [], [], {}
    for train_name, train_from in TRAIN.items():
        for region in REGIONS:
            for h in HORIZONS:
                pred, f, n_train = forecast(df, region, h, train_from)
                for m, v in metrics(pred).items():
                    rows.append({"train": train_name, "region": region, "horizon": h, "model": m,
                                 "n_train": n_train, "n_test": len(pred), **v})
                if train_name == MAIN_TRAIN:
                    preds.append(pred)
                    fits[(region, h)] = f
    return pd.DataFrame(rows), pd.concat(preds, ignore_index=True), fits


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


def chart_forecast(preds: pd.DataFrame, h: int = 13) -> None:
    p = preds[(preds["region"] == "TotalCH") & (preds["horizon_weeks"] == h)].sort_values("target_week")
    fig, ax = plt.subplots(figsize=(10, 4.2))
    x = p["target_week"]
    ax.plot(x, p["climatology_pct"], color=COLORS["climatology"], lw=1.5, ls="--",
            label=LABEL["climatology"])
    ax.plot(x, p["reservoir_pct"], color=COLORS["reservoir"], lw=1.5, label=LABEL["reservoir"])
    ax.plot(x, p["weather_pct"], color=COLORS["weather"], lw=2, label=LABEL["weather"])
    ax.plot(x, p["actual_pct"], color=COLORS["actual"], lw=2.2, label=LABEL["actual"])
    ax.set_ylim(0, 100)
    style(ax, f"Swiss reservoir fill: forecast {h} weeks ahead vs. actual",
          "TotalCH, test period 2024-2026 (not used for training), % of capacity", "% full")
    ax.legend(frameon=False, fontsize=8, loc="lower left", ncol=4)
    save(fig, "rq2_forecast_vs_actual.png")


def chart_skill(scores: pd.DataFrame) -> None:
    s = scores[(scores["train"] == MAIN_TRAIN)]
    fig, axes = plt.subplots(1, len(REGIONS), figsize=(14, 3.8), sharey=True)
    for ax, region in zip(axes, REGIONS):
        r = s[s["region"] == region]
        for m in MODELS:
            mm = r[r["model"] == m].sort_values("horizon")
            ax.plot(mm["horizon"], mm["mae"], color=COLORS[m], lw=2, marker="o", ms=6,
                    ls="--" if m == "climatology" else "-", label=LABEL[m])
        ax.set_xticks(HORIZONS)
        ax.set_xlabel("Horizon (weeks)", color=INK_2, fontsize=8)
        style(ax, region)
    axes[0].set_ylabel("Mean absolute error (pp)", color=INK_2, fontsize=9)
    axes[0].legend(frameon=False, fontsize=8, loc="upper left")
    fig.suptitle("Forecast error on 2024-2026 by horizon and region (lower is better)",
                 x=0.01, ha="left", fontsize=11, color=INK)
    fig.tight_layout()
    save(fig, "rq2_error_by_horizon.png")


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------
def results_md(scores: pd.DataFrame, preds: pd.DataFrame, fits: dict) -> str:
    def table(train: str) -> list[str]:
        s = scores[scores["train"] == train]
        lines = ["| Region | h (weeks) | n train / test | MAE clim. | MAE persist. | MAE reservoir "
                 "| MAE + weather | Skill vs. reservoir | Skill vs. clim. |",
                 "|---|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for region in REGIONS:
            for h in HORIZONS:
                r = s[(s["region"] == region) & (s["horizon"] == h)].set_index("model")
                mae = r["mae"]
                lines.append(
                    f"| {region} | {h} | {int(r['n_train'].iloc[0])} / {int(r['n_test'].iloc[0])} | "
                    f"{mae['climatology']:.1f} | {mae['persistence']:.1f} | {mae['reservoir']:.1f} | "
                    f"{mae['weather']:.1f} | {1 - mae['weather'] / mae['reservoir']:+.0%} | "
                    f"{1 - mae['weather'] / mae['climatology']:+.0%} |")
        return lines

    first, last = preds["target_week"].min().date(), preds["target_week"].max().date()
    lines = [
        "# RQ2 results: forecasting reservoir levels from weather and snow anomalies", "",
        "Generated by `analysis/rq2_reservoir_forecast.py` from Athena view "
        "`swissenergy.v_rq2_reservoir`. Do not edit by hand; rerun the script.", "",
        f"Target: reservoir fill h weeks ahead (forecast as anomaly vs. the 2000-2020 mean of "
        f"the same ISO week). Train on target weeks 2015-2023, test on {first} .. {last}. "
        f"Errors in percentage points (pp) of fill; skill = 1 - MAE(model) / MAE(reference), "
        f"positive = better than the reference.", "",
        "Models: **climatology** (normal year), **persistence** (today's anomaly stays), "
        "**reservoir only** (today's anomaly, fitted), **reservoir + weather** (adds snow depth, "
        "precipitation and temperature anomalies, snow interacted with the season).", "",
        "## Test-period accuracy (train 2015-2023)", "", *table(MAIN_TRAIN), "",
        "## Robustness: train 2000-2023", "", *table("2000-2023"), "",
        "## Coefficients, TotalCH (reservoir + weather, train 2015-2023, HAC SE)", "",
        "| Term | h = 4 | h = 13 | h = 26 |", "|---|---:|---:|---:|",
    ]
    for term in ["const", *FEATURES["weather"]]:
        cells = []
        for h in HORIZONS:
            f = fits[("TotalCH", h)]["weather"]
            cells.append(f"{f.params[term]:+.3f} (p {f.pvalues[term]:.3f})")
        lines.append(f"| {term} | " + " | ".join(cells) + " |")
    lines += ["", "## Charts", "",
              "* `charts/rq2_forecast_vs_actual.png` TotalCH, 13-week forecast vs. actual, test period",
              "* `charts/rq2_error_by_horizon.png` MAE by horizon, model and region", "",
              "## Caveats", "",
              "* The test period is short (about 2.9 years with only three melt seasons, "
              "2024-2026) and overlapping forecasts are not independent.",
              "* Reservoir operation is an economic decision (prices, export, the 2022 winter "
              "reserve), not only hydrology; the models ignore it.",
              "* Regional values approximate catchments by canton borders.", ""]
    return "\n".join(lines)


def main() -> int:
    CHARTS.mkdir(exist_ok=True)
    OUT.mkdir(exist_ok=True)
    df = load()
    scores, preds, fits = run(df)
    preds.to_csv(OUT / "rq2_predictions.csv", index=False)
    chart_forecast(preds)
    chart_skill(scores)
    text = results_md(scores, preds, fits)
    RESULTS_MD.write_text(text, encoding="utf-8")
    print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
