"""Business questions BQ2-BQ5 from the midterm (personas Claudia, Reto, Lena).

BQ2 (Claudia)  Which past years looked most like this year, and what premium followed?
               Analog years: hydro state of Switzerland in the same ISO week of every
               earlier hydro year (fill anomaly, 4-week snow anomaly, 13-week
               precipitation anomaly), z-scored, Euclidean distance, ranked. For each
               analog: mean premium vs. neighbours in the next 13 weeks and in the
               rest of that winter (until the end of March).
BQ3 (Reto)     How does each region's reservoir level compare with its 10-year range?
               Band = min / mean / max fill of the same ISO week in the 10 previous
               calendar years, for every week since 2010 and every SFOE region.
BQ4 (Reto)     How fast do precipitation anomalies reach regional reservoirs?
               Lag profile: correlation of the weekly precipitation anomaly (week t)
               with the anomaly of the weekly storage change (week t + L), L = 0..16,
               per region and season of the rain week (summer Apr-Sep, winter Oct-Mar).
               Storage-change anomaly = change minus the 2000-2020 mean change of the
               same ISO week (removes the melt/drawdown cycle).
BQ5 (Lena)     How stable is the snow / reservoir / premium relationship 2015-2026?
               RQ1 national model (rq1_robustness_and_charts.fit) on rolling 3-year
               windows, moved by one quarter: winter effects of fill, snow and gas
               with 95% confidence intervals.

Data: Athena views v_rq2_reservoir and v_weekly_wide (Gold). Associations,
not causal effects; see analysis/rq1_results.md for the RQ1 model itself.

Outputs
    analysis/bq_results.md             results summary (committed, regenerated)
    analysis/charts/bq*.png            report and dashboard charts (committed)
    tables for the dashboard           python scripts/publish_results.py (gold_bq*)

Usage:
    python analysis/business_questions.py
"""

from __future__ import annotations

import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rq1_robustness_and_charts as rq1r  # noqa: E402
import rq1_winter_premium_ols as rq1  # noqa: E402
from athena_io import read_sql  # noqa: E402
from rq1_robustness_and_charts import BLUE, GRID, INK, INK_2, ORANGE, save, style  # noqa: E402

HERE = Path(__file__).resolve().parent
RESULTS_MD = HERE / "bq_results.md"
REGIONS = ["TotalCH", "Wallis", "Graubuenden", "Tessin", "UebrigCH"]
REGION_LABEL = {"TotalCH": "Switzerland", "Wallis": "Valais", "Graubuenden": "Graubünden",
                "Tessin": "Ticino", "UebrigCH": "Rest of CH"}
BAND_YEARS = 10
MAX_LAG = 16
ANALOG_FEATURES = {"fill_anom": "Reservoir fill anomaly (pp)",
                   "snow_anom_4w": "Snow depth anomaly, 4-week mean (cm)",
                   "precip_anom_13w": "Precipitation anomaly, 13-week sum (mm)"}
ROLL_WEEKS, ROLL_STEP = 156, 13
GREEN = "#00b894"


# --------------------------------------------------------------------------
# data
# --------------------------------------------------------------------------
def load_hydro() -> pd.DataFrame:
    df = read_sql("SELECT week_start, region, iso_year, iso_week, hydro_year, is_winter, is_complete, "
                  "fill_end_pct, fill_end_anom_pp, stored_change_gwh, capacity_gwh, "
                  "snow_depth_anom_cm, precip_anom_mm "
                  "FROM swissenergy.v_rq2_reservoir WHERE week_start >= DATE '1999-01-04'")
    return df.sort_values(["region", "week_start"]).reset_index(drop=True)


def load_market() -> pd.DataFrame:
    return read_sql("SELECT week_start, hydro_year, month_start, is_winter, "
                    f"{rq1.TARGET} FROM swissenergy.v_weekly_wide ORDER BY week_start")


def latest_week(hydro: pd.DataFrame) -> pd.Timestamp:
    """Latest complete week with reservoir and snow data for Switzerland."""
    t = hydro[(hydro["region"] == "TotalCH") & hydro["is_complete"]].dropna(
        subset=["fill_end_anom_pp", "snow_depth_anom_cm"])
    return t["week_start"].max()


# --------------------------------------------------------------------------
# BQ2: analog years
# --------------------------------------------------------------------------
def analog_years(hydro: pd.DataFrame, market: pd.DataFrame) -> tuple[pd.DataFrame, pd.Timestamp]:
    t = hydro[hydro["region"] == "TotalCH"].set_index("week_start").sort_index()
    t = t.reindex(pd.date_range(t.index.min(), t.index.max(), freq="7D"))
    feats = pd.DataFrame({
        "fill_anom": t["fill_end_anom_pp"],
        "snow_anom_4w": t["snow_depth_anom_cm"].rolling(4, min_periods=3).mean(),
        "precip_anom_13w": t["precip_anom_mm"].rolling(13, min_periods=10).mean() * 13,
        "iso_week": t["iso_week"], "hydro_year": t["hydro_year"]})
    ref = latest_week(hydro)
    ref_row = feats.loc[ref]
    # the same ISO week in every earlier hydro year (week 53 -> week 52)
    week = min(int(ref_row["iso_week"]), 52)
    cand = feats[(feats["iso_week"].clip(upper=52) == week)
                 & (feats["hydro_year"] < ref_row["hydro_year"])].dropna(subset=list(ANALOG_FEATURES))
    cand = cand[~cand.index.duplicated()]
    sd = cand[list(ANALOG_FEATURES)].std()
    z = (cand[list(ANALOG_FEATURES)] - ref_row[list(ANALOG_FEATURES)].astype(float)) / sd
    out = cand.assign(distance=np.sqrt((z ** 2).sum(axis=1)))
    out.index.name = "analog_week"
    out = out.reset_index()

    prem = market.set_index("week_start")[rq1.TARGET]
    rows = []
    for r in out.itertuples():
        nxt = prem[(prem.index > r.analog_week) & (prem.index <= r.analog_week + pd.DateOffset(weeks=13))]
        end_winter = pd.Timestamp(int(r.hydro_year), 4, 1)  # winter ends with March of the hydro year
        rest = prem[(prem.index > r.analog_week) & (prem.index < end_winter)]
        rows.append({"premium_next_13w": nxt.mean() if len(nxt) >= 10 else np.nan,
                     "premium_rest_of_winter": rest.mean() if len(rest) >= 0.75 * max(
                         (end_winter - r.analog_week).days / 7 - 1, 1) else np.nan})
    out = pd.concat([out, pd.DataFrame(rows)], axis=1).sort_values("distance").reset_index(drop=True)
    out.insert(0, "rank", np.arange(1, len(out) + 1))
    out["reference_week"] = ref
    for c, v in ref_row[list(ANALOG_FEATURES)].items():
        out[f"reference_{c}"] = float(v)
    out["hydro_year"] = out["hydro_year"].astype(int)
    return out.drop(columns="iso_week"), ref


def chart_analogs(an: pd.DataFrame, ref: pd.Timestamp, top: int = 5) -> None:
    d = an.dropna(subset=["premium_rest_of_winter"])
    fig, ax = plt.subplots(figsize=(8, 4.5))
    ax.axhline(0, color=INK_2, lw=0.8)
    is_top = d["rank"] <= d["rank"].nsmallest(top).max()
    ax.scatter(d.loc[~is_top, "distance"], d.loc[~is_top, "premium_rest_of_winter"], s=36,
               color=GRID, edgecolor=INK_2, lw=0.6, label="Other years", zorder=2)
    ax.scatter(d.loc[is_top, "distance"], d.loc[is_top, "premium_rest_of_winter"], s=60,
               color=BLUE, edgecolor="white", lw=1, label=f"{top} closest analogs", zorder=3)
    for r in d.itertuples():
        ax.annotate(f"{r.hydro_year - 1}/{str(r.hydro_year)[2:]}", (r.distance, r.premium_rest_of_winter),
                    xytext=(5, 3), textcoords="offset points", fontsize=7.5, color=INK)
    style(ax, "Which past winters looked like this one?",
          f"Hydro state of Switzerland in ISO week {ref.isocalendar().week} vs. the same week of earlier years "
          f"(reference week {ref.date()}). Only winters with price data (2015+).",
          "Mean premium rest of winter (EUR/MWh)")
    ax.set_xlabel("Distance to this year (z-scored fill, snow, precipitation anomalies)", color=INK_2, fontsize=9)
    ax.legend(frameon=False, fontsize=8, loc="upper right")
    save(fig, "bq2_analog_years.png")


# --------------------------------------------------------------------------
# BQ3: 10-year band
# --------------------------------------------------------------------------
def reservoir_band(hydro: pd.DataFrame) -> pd.DataFrame:
    d = hydro.dropna(subset=["fill_end_pct"]).copy()
    d["band_week"] = d["iso_week"].clip(upper=52)
    rows = []
    for (region, wk), g in d.groupby(["region", "band_week"]):
        g = g.set_index("iso_year")["fill_end_pct"]
        g = g[~g.index.duplicated()]
        for year in g.index:
            prev = g[(g.index >= year - BAND_YEARS) & (g.index < year)]
            if len(prev) >= 8:
                rows.append({"region": region, "iso_year": year, "band_week": wk,
                             "band_min_pct": prev.min(), "band_mean_pct": prev.mean(),
                             "band_max_pct": prev.max(), "band_years": len(prev)})
    band = pd.DataFrame(rows)
    out = d.merge(band, on=["region", "iso_year", "band_week"], how="inner")
    out["position"] = np.select([out["fill_end_pct"] < out["band_min_pct"],
                                 out["fill_end_pct"] > out["band_max_pct"]], ["below", "above"], "within")
    out["pp_vs_band_mean"] = out["fill_end_pct"] - out["band_mean_pct"]
    cols = ["week_start", "region", "iso_year", "iso_week", "fill_end_pct", "band_min_pct",
            "band_mean_pct", "band_max_pct", "band_years", "position", "pp_vs_band_mean"]
    return out[cols].sort_values(["region", "week_start"]).reset_index(drop=True)


def chart_band(band: pd.DataFrame, ref: pd.Timestamp) -> None:
    start = ref - pd.DateOffset(weeks=52)
    fig, axes = plt.subplots(1, 5, figsize=(15, 3.9), sharey=True)
    fig.subplots_adjust(wspace=0.15)
    for ax, region in zip(axes, REGIONS):
        b = band[(band["region"] == region) & (band["week_start"] > start) & (band["week_start"] <= ref)]
        ax.fill_between(b["week_start"], b["band_min_pct"], b["band_max_pct"], color=GRID, lw=0,
                        label="10-year range")
        ax.plot(b["week_start"], b["band_mean_pct"], color=INK_2, lw=1, ls=(0, (3, 2)), label="10-year mean")
        ax.plot(b["week_start"], b["fill_end_pct"], color=BLUE, lw=2, label="Last 52 weeks")
        last = b.iloc[-1]
        ax.scatter([last["week_start"]], [last["fill_end_pct"]], color=BLUE, s=24, zorder=3)
        ax.set_title(f"{REGION_LABEL[region]}\n{last['fill_end_pct']:.0f} %, "
                     f"{last['pp_vs_band_mean']:+.0f} pp vs. mean\n{last['position']} the 10-year range",
                     loc="left", fontsize=9, color=INK)
        for side in ("top", "right"):
            ax.spines[side].set_visible(False)
        for side in ("left", "bottom"):
            ax.spines[side].set_color(GRID)
        ax.tick_params(colors=INK_2, labelsize=7.5)
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%b"))
        ax.grid(axis="y", color=GRID, lw=0.8)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("Reservoir fill (%)", color=INK_2, fontsize=9)
    axes[0].legend(frameon=False, fontsize=7.5, loc="lower left")
    fig.suptitle(f"Reservoir fill vs. the previous 10 years, week of {ref.date()}",
                 x=0.01, ha="left", fontsize=12, color=INK, y=1.13)
    save(fig, "bq3_reservoir_band.png")


# --------------------------------------------------------------------------
# BQ4: lag profile precipitation -> storage change
# --------------------------------------------------------------------------
def lag_profile(hydro: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for region in REGIONS:
        g = hydro[hydro["region"] == region].set_index("week_start").sort_index()
        g = g[~g.index.duplicated()]
        g = g.reindex(pd.date_range(g.index.min(), g.index.max(), freq="7D"))
        wk = g["iso_week"].clip(upper=52)
        ref = g[(g.index.year >= 2000) & (g.index.year <= 2020)]
        clim = ref.groupby(ref["iso_week"].clip(upper=52))["stored_change_gwh"].mean()
        change_anom = g["stored_change_gwh"] - wk.map(clim)
        precip = g["precip_anom_mm"]
        winter = g["is_winter"].astype("boolean")
        for season, mask in (("summer", winter == False), ("winter", winter == True)):  # noqa: E712
            for lag in range(MAX_LAG + 1):
                pair = pd.DataFrame({"p": precip, "c": change_anom.shift(-lag)})[mask.fillna(False)].dropna()
                pair = pair[pair.index >= "2000-01-01"]
                r = pair["p"].corr(pair["c"])
                rows.append({"region": region, "season": season, "lag_weeks": lag, "corr": r,
                             "n": len(pair), "sig_threshold": 1.96 / np.sqrt(len(pair))})
    return pd.DataFrame(rows)


def lag_summary(lags: pd.DataFrame) -> pd.DataFrame:
    out = []
    for (region, season), g in lags.groupby(["region", "season"]):
        best = g.loc[g["corr"].idxmax()]
        sig = g[g["corr"] > g["sig_threshold"]]
        cum = g.sort_values("lag_weeks")["corr"].clip(lower=0).cumsum()
        half = int(g.sort_values("lag_weeks")["lag_weeks"][cum >= cum.iloc[-1] / 2].iloc[0]) if cum.iloc[-1] > 0 else None
        out.append({"region": region, "season": season, "peak_lag_weeks": int(best["lag_weeks"]),
                    "peak_corr": best["corr"],
                    "last_significant_lag": int(sig["lag_weeks"].max()) if len(sig) else None,
                    "half_response_lag": half})
    return pd.DataFrame(out)


def chart_lags(lags: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 2, figsize=(11, 4), sharey=True)
    colors = {"TotalCH": INK, "Wallis": BLUE, "Graubuenden": ORANGE, "Tessin": GREEN, "UebrigCH": "#9b59b6"}
    for ax, season in zip(axes, ("summer", "winter")):
        s = lags[lags["season"] == season]
        thr = s["sig_threshold"].max()
        ax.axhspan(-thr, thr, color=GRID, lw=0, label="Not significant (95 %)")
        ax.axhline(0, color=INK_2, lw=0.8)
        for region in REGIONS:
            r = s[s["region"] == region]
            ax.plot(r["lag_weeks"], r["corr"], color=colors[region], lw=2 if region == "TotalCH" else 1.5,
                    marker="o", ms=3, label=REGION_LABEL[region])
        style(ax, f"Rain in {'summer (Apr-Sep)' if season == 'summer' else 'winter (Oct-Mar)'}",
              None, "Correlation" if season == "summer" else None)
        ax.set_xlabel("Weeks after the rain anomaly", color=INK_2, fontsize=9)
    axes[1].legend(frameon=False, fontsize=8, loc="upper right")
    fig.suptitle("How fast does a precipitation anomaly show up in reservoir storage?",
                 x=0.01, ha="left", fontsize=12, color=INK, y=1.08)
    fig.text(0.01, 1.0, "Correlation of the weekly precipitation anomaly with the storage-change anomaly "
             "L weeks later, 2000-2026", fontsize=9, color=INK_2)
    save(fig, "bq4_precip_lag_profile.png")


# --------------------------------------------------------------------------
# BQ5: rolling-window RQ1
# --------------------------------------------------------------------------
STABILITY_DRIVERS = {"fill_end_anom_pp_totalch": "Reservoir fill (per pp)",
                     "snow_depth_anom_cm_totalch": "Snow depth (per cm)",
                     "gas_eu_usd_mmbtu": "Gas (per USD/mmbtu)"}


def rolling_effects() -> pd.DataFrame:
    df = rq1.load()
    weeks = df["week_start"].sort_values().unique()
    rows = []
    for start_i in range(0, len(weeks) - ROLL_WEEKS + 1, ROLL_STEP):
        win = df[(df["week_start"] >= weeks[start_i]) & (df["week_start"] <= weeks[start_i + ROLL_WEEKS - 1])]
        res = rq1r.fit(win, rq1.TARGET)
        for drv in STABILITY_DRIVERS:
            e = res["effects"][(drv, "winter")]
            rows.append({"window_start": pd.Timestamp(weeks[start_i]),
                         "window_end": pd.Timestamp(weeks[start_i + ROLL_WEEKS - 1]),
                         "driver": drv, "season": "winter", "effect": e["effect"],
                         "ci_low": e["effect"] - 1.96 * e["se"], "ci_high": e["effect"] + 1.96 * e["se"],
                         "p": e["p"], "n": res["n"], "r2": res["r2"]})
    out = pd.DataFrame(rows)
    out["window_mid"] = out["window_start"] + (out["window_end"] - out["window_start"]) / 2
    return out


def chart_rolling(roll: pd.DataFrame) -> None:
    fig, axes = plt.subplots(1, 3, figsize=(13, 3.8))
    for ax, (drv, label) in zip(axes, STABILITY_DRIVERS.items()):
        r = roll[roll["driver"] == drv]
        ax.axhline(0, color=INK_2, lw=0.8)
        ax.fill_between(r["window_mid"], r["ci_low"], r["ci_high"], color=BLUE, alpha=0.15, lw=0,
                        label="95 % interval")
        ax.plot(r["window_mid"], r["effect"], color=BLUE, lw=2, label="Winter effect")
        style(ax, label, None, "EUR/MWh premium per unit" if ax is axes[0] else None)
        ax.xaxis.set_major_formatter(matplotlib.dates.DateFormatter("%Y"))
    axes[0].legend(frameon=False, fontsize=8, loc="lower left")
    fig.suptitle("Is the relationship stable? RQ1 winter effects on rolling 3-year windows",
                 x=0.01, ha="left", fontsize=12, color=INK, y=1.09)
    fig.text(0.01, 1.01, "National model, windows moved by one quarter, plotted at the window centre; "
             "Newey-West 95 % intervals", fontsize=9, color=INK_2)
    save(fig, "bq5_rolling_effects.png")


# --------------------------------------------------------------------------
# summary
# --------------------------------------------------------------------------
def results_md(an, ref, band, lags, lag_sum, roll) -> str:
    L = ["# Business questions BQ2-BQ5: results", "",
         f"Generated by `analysis/business_questions.py` on Gold as of the reference week "
         f"**{ref.date()}** (latest complete week with reservoir and snow data). "
         "Associations, not causal effects.", ""]

    r0 = an.iloc[0]
    L += ["## BQ2 (Claudia): which past years looked most like this year?", "",
          f"This year in ISO week {ref.isocalendar().week}: fill anomaly "
          f"{r0['reference_fill_anom']:+.1f} pp, snow anomaly (4 weeks) {r0['reference_snow_anom_4w']:+.1f} cm, "
          f"precipitation anomaly (13 weeks) {r0['reference_precip_anom_13w']:+.0f} mm. "
          "Distance = Euclidean on z-scored anomalies. Premium = Swiss price minus the mean of DE, FR, "
          "IT_NORD (EUR/MWh); available from 2015.", "",
          "| Rank | Winter | Analog week | Distance | Fill anom (pp) | Snow anom (cm) | Precip anom (mm) "
          "| Premium next 13 weeks | Premium rest of winter |",
          "|---:|---|---|---:|---:|---:|---:|---:|---:|"]
    for r in an.head(10).itertuples():
        fmt = lambda v: "n/a" if pd.isna(v) else f"{v:+.1f}"  # noqa: E731
        L.append(f"| {r.rank} | {r.hydro_year - 1}/{str(r.hydro_year)[2:]} | {r.analog_week.date()} | "
                 f"{r.distance:.2f} | {r.fill_anom:+.1f} | {r.snow_anom_4w:+.1f} | {r.precip_anom_13w:+.0f} | "
                 f"{fmt(r.premium_next_13w)} | {fmt(r.premium_rest_of_winter)} |")
    with_p = an.dropna(subset=["premium_rest_of_winter"])
    top = with_p.head(3)
    L += ["", f"Closest three winters with price data: "
          + ", ".join(f"{r.hydro_year - 1}/{str(r.hydro_year)[2:]} ({r.premium_rest_of_winter:+.1f})"
                      for r in top.itertuples())
          + f"; mean of all {len(with_p)} winters with price data: {with_p['premium_rest_of_winter'].mean():+.1f} EUR/MWh. "
          "Gas prices are not part of the similarity: an analog says what the hydrology alone suggests.",
          "", "Chart: `analysis/charts/bq2_analog_years.png`", ""]

    cur = band[band["week_start"] == band["week_start"].max()]
    L += ["## BQ3 (Reto): reservoir level vs. the 10-year range", "",
          f"Week {band['week_start'].max().date()}; band = same ISO week of the previous {BAND_YEARS} years.", "",
          "| Region | Fill (%) | 10-year min | 10-year mean | 10-year max | vs. mean (pp) | Position |",
          "|---|---:|---:|---:|---:|---:|---|"]
    for region in REGIONS:
        r = cur[cur["region"] == region]
        if len(r):
            r = r.iloc[0]
            L.append(f"| {REGION_LABEL[region]} | {r.fill_end_pct:.1f} | {r.band_min_pct:.1f} | "
                     f"{r.band_mean_pct:.1f} | {r.band_max_pct:.1f} | {r.pp_vs_band_mean:+.1f} | {r.position} |")
    share = band[band["week_start"] >= "2015-01-01"].groupby("region")["position"].value_counts(normalize=True)
    L += ["", "Share of weeks since 2015 outside the band: " + ", ".join(
        f"{REGION_LABEL[reg]} {100 * (1 - share.get((reg, 'within'), 0)):.0f} %" for reg in REGIONS),
          "", "Chart: `analysis/charts/bq3_reservoir_band.png`", ""]

    L += ["## BQ4 (Reto): how fast do precipitation anomalies reach the reservoirs?", "",
          "Correlation of the weekly precipitation anomaly with the anomaly of the weekly storage "
          "change L = 0..16 weeks later (2000-2026). Peak = lag with the highest correlation; "
          "half response = lag by which half of the positive correlation has accumulated.", "",
          "| Region | Rain in | Peak lag (weeks) | Peak correlation | Half response (weeks) | Last significant lag |",
          "|---|---|---:|---:|---:|---:|"]
    for r in lag_sum.sort_values(["season", "region"]).itertuples():
        L.append(f"| {REGION_LABEL[r.region]} | {r.season} | {r.peak_lag_weeks} | {r.peak_corr:.2f} | "
                 f"{'n/a' if pd.isna(r.half_response_lag) else int(r.half_response_lag)} | "
                 f"{'none' if pd.isna(r.last_significant_lag) else int(r.last_significant_lag)} |")
    L += ["", "Chart: `analysis/charts/bq4_precip_lag_profile.png`", ""]

    L += ["## BQ5 (Lena): is the relationship stable over 2015-2026?", "",
          f"RQ1 national model on rolling {ROLL_WEEKS // 52}-year windows moved by {ROLL_STEP} weeks "
          f"({roll['window_start'].nunique()} windows). Winter effect per unit (EUR/MWh), 95 % interval.", "",
          "| Driver | Windows with expected sign | Significant (p < 0.05) | Min effect | Max effect | First window | Last window |",
          "|---|---:|---:|---:|---:|---:|---:|"]
    expected = {"fill_end_anom_pp_totalch": -1, "snow_depth_anom_cm_totalch": -1, "gas_eu_usd_mmbtu": 1}
    for drv, label in STABILITY_DRIVERS.items():
        r = roll[roll["driver"] == drv].sort_values("window_start")
        sign = (np.sign(r["effect"]) == expected[drv]).sum()
        L.append(f"| {label} | {sign}/{len(r)} | {(r['p'] < 0.05).sum()}/{len(r)} | {r['effect'].min():+.2f} | "
                 f"{r['effect'].max():+.2f} | {r['effect'].iloc[0]:+.2f} | {r['effect'].iloc[-1]:+.2f} |")
    L += ["", "Chart: `analysis/charts/bq5_rolling_effects.png`", ""]
    return "\n".join(L)


def run() -> dict[str, pd.DataFrame]:
    hydro, market = load_hydro(), load_market()
    an, ref = analog_years(hydro, market)
    band = reservoir_band(hydro)
    lags = lag_profile(hydro)
    lag_sum = lag_summary(lags)
    roll = rolling_effects()
    chart_analogs(an, ref)
    chart_band(band, ref)
    chart_lags(lags)
    chart_rolling(roll)
    RESULTS_MD.write_text(results_md(an, ref, band, lags, lag_sum, roll), encoding="utf-8")
    return {"analogs": an, "band": band, "lags": lags, "lag_summary": lag_sum, "rolling": roll}


def main() -> int:
    run()
    print(RESULTS_MD.read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
