"""Draw the report diagrams in the style of architecture.png.

Outputs (docs/architecture/):
  star_schema.png          Gold star schema + Silver tables with natural keys (report §4.3, §6.2)
  ingestion_timeline.png   when each source is fetched and how Silver/Gold follow (report §3.2)
  transformation_flow.png  Bronze -> Silver -> Gold -> views -> results -> dashboard (report §5.1)

Run: python docs/architecture/make_diagrams.py  (no AWS access needed)
"""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

HERE = Path(__file__).resolve().parent
INK, INK_2 = "#191919", "#666666"
BLUE, ORANGE = "#257de0", "#f47230"
# layer colours as in architecture.png: (fill, border)
LAYER = {
    "source": ("#f5f5f5", "#c8c8c8"),
    "bronze": ("#fbece3", ORANGE),
    "silver": ("#eef1f4", "#8a96a3"),
    "gold": ("#fdf6dc", "#c9a227"),
    "use": ("#eaf2fc", BLUE),
    "code": ("#ffffff", ORANGE),
}


def canvas(w: float, h: float, title: str, subtitle: str):
    fig = plt.figure(figsize=(w, h), dpi=150)
    ax = fig.add_axes((0, 0, 1, 1))
    ax.set_xlim(0, w * 10)
    ax.set_ylim(0, h * 10)
    ax.axis("off")
    ax.text(3, h * 10 - 4, title, fontsize=15, weight="bold", color=INK, va="top")
    ax.text(3, h * 10 - 8.5, subtitle, fontsize=8.5, color=INK_2, va="top")
    return fig, ax


def box(ax, x, y, w, h, layer, title, lines=(), title_size=10, line_size=7.6, key_lines=0):
    """Box with top-left anchored text. y is the top edge. key_lines = first n lines in bold."""
    fill, edge = LAYER[layer]
    ax.add_patch(FancyBboxPatch((x, y - h), w, h, boxstyle="round,pad=0,rounding_size=1.2",
                                fc=fill, ec=edge, lw=1.3))
    ax.text(x + 1.5, y - 1.6, title, fontsize=title_size, weight="bold", color=INK, va="top")
    for i, line in enumerate(lines):
        ax.text(x + 1.5, y - 5.0 - i * 2.55, line, fontsize=line_size, va="top",
                color=INK if i < key_lines else INK_2, weight="bold" if i < key_lines else "normal")


def arrow(ax, x1, y1, x2, y2, label=None, style="-|>", ls="-", rad=0.0, color=INK_2):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=11,
                                 color=color, lw=1.2, ls=ls,
                                 connectionstyle=f"arc3,rad={rad}", shrinkA=0, shrinkB=0))
    if label:
        ax.text((x1 + x2) / 2, (y1 + y2) / 2 + 0.8, label, fontsize=7, color=INK_2,
                ha="center", va="bottom")


def heading(ax, x, y, text):
    ax.text(x, y, text.upper(), fontsize=8.5, weight="bold", color=INK_2, va="bottom")


def save(fig, name):
    fig.savefig(HERE / name, dpi=150, facecolor="white")
    plt.close(fig)
    print(f"wrote {HERE / name}")


# ---------------------------------------------------------------------------
def star_schema():
    fig, ax = canvas(15, 10.6, "Data model: Silver tables and the Gold star schema",
                     "PK = primary key (natural key in Silver) · FK = foreign key · "
                     "all timestamps UTC · Silver time series partitioned by year · "
                     "QC flag columns (qc_flag_*, qc_detail) on every Silver table not shown")
    top = 90
    heading(ax, 3, top + 1, "Silver (clean/, Parquet, 9 tables)")
    # Silver: market
    box(ax, 3, top, 30, 17, "silver", "entsoe_prices",
        ["PK timestamp_utc, zone, sequence, resolution", "zone (CH, DE, FR, IT_NORD), price_eur_mwh",
         "duration_minutes, ingested_at, source_key", "partition: year"], key_lines=1)
    box(ax, 3, top - 19, 30, 14.5, "silver", "entsoe_load",
        ["PK timestamp_utc, zone, resolution", "load_mw, duration_minutes", "partition: year"], key_lines=1)
    box(ax, 3, top - 35.5, 30, 17, "silver", "entsoe_generation",
        ["PK timestamp_utc, zone, psr_type, direction,", "      resolution",
         "psr_name, generation_mw, duration_minutes", "partition: year"], key_lines=2)
    box(ax, 3, top - 54.5, 30, 14.5, "silver", "worldbank_commodities",
        ["PK month, commodity", "unit, price (nominal USD)", "e.g. 'Natural gas, Europe' (TTF)"], key_lines=1)
    # Silver: hydro
    box(ax, 36, top, 30, 17, "silver", "meteoswiss_daily",
        ["PK collection, station_abbr, date", "FK station_abbr → meteoswiss_stations",
         "temp_*_c, precip_mm, snow_depth_cm, …", "partition: year"], key_lines=2)
    box(ax, 36, top - 19, 30, 14.5, "silver", "meteoswiss_stations",
        ["PK collection, station_abbr", "canton → sfoe_region, height_masl, lat, lon"], key_lines=1)
    box(ax, 36, top - 35.5, 30, 17, "silver", "slf_snow_daily",
        ["PK network, station_code, date", "FK station_code → slf_stations",
         "hs_cm, hn_1d_cm, hnw_1d_mm", "partition: year"], key_lines=2)
    box(ax, 36, top - 54.5, 30, 14.5, "silver", "slf_stations",
        ["PK network, station_code", "canton → sfoe_region, elevation_masl"], key_lines=1)
    box(ax, 36, top - 71, 30, 12, "silver", "sfoe_reservoirs",
        ["PK week_date, region", "stored_gwh, capacity_gwh, fill_pct"], key_lines=1)
    arrow(ax, 51, top - 17, 51, top - 19, style="-")
    arrow(ax, 51, top - 52.5, 51, top - 54.5, style="-")
    ax.text(52, top - 18.4, "n:1", fontsize=7, color=INK_2)
    ax.text(52, top - 53.9, "n:1", fontsize=7, color=INK_2)

    # Gold star
    gx = 80
    heading(ax, gx, top + 1, "Gold (gold/, Parquet, Athena CTAS, weekly grain)")
    box(ax, gx + 17, top - 30, 32, 17, "gold", "gold_dim_week  (dimension)",
        ["PK week_start (ISO week, Monday, UTC)", "week_end, iso_year, iso_week",
         "month_start (Thursday rule), hydro_year", "is_winter (Oct–Mar), is_complete"], key_lines=1)
    box(ax, gx, top, 32, 25, "gold", "gold_market_weekly  (fact)",
        ["PK/FK week_start", "price_{ch,de,fr,it_nord}_eur_mwh",
         "premium_vs_{de,fr,it_nord,neighbours}", "load_mwh, gen_*_mwh, ch_price_hours",
         "gas_eu_usd_mmbtu, gas_month", "",
         "from: entsoe_*, worldbank_commodities"], key_lines=1)
    box(ax, gx + 36, top, 32, 25, "gold", "gold_hydro_weekly  (fact)",
        ["PK week_start, region   FK week_start", "region = degenerate dimension",
         "temp, precip, snow, new snow (+ _anom)", "stored_end_gwh, stored_change_gwh",
         "fill_end_pct, fill_end_anom_pp", "",
         "from: meteoswiss_*, slf_*, sfoe_reservoirs"], key_lines=1)
    arrow(ax, gx + 16, top - 25, gx + 24, top - 30, style="-")
    arrow(ax, gx + 52, top - 25, gx + 44, top - 30, style="-")
    ax.text(gx + 15, top - 29, "n:1", fontsize=7, color=INK_2)
    ax.text(gx + 50, top - 29, "n:1", fontsize=7, color=INK_2)

    heading(ax, gx, top - 51, "Views and result tables (read by models and dashboard)")
    box(ax, gx, top - 53, 32, 16, "gold", "Views (Athena)",
        ["v_weekly_wide: 1 row per week, all regions", "v_hydro_regional_wide",
         "v_rq2_reservoir: RQ2 features", "v_pipeline_status: rows, dates, QC flags"])
    box(ax, gx + 36, top - 53, 32, 16, "use", "Result tables (Python → gold/results/)",
        ["gold_rq1_effects", "gold_rq2_predictions, gold_rq2_scores",
         "gold_bq2_analog_years, gold_bq3_reservoir_band", "gold_bq4_lag_profile, gold_bq5_rolling_effects"])

    # lineage arrows Silver -> Gold
    arrow(ax, 67, top - 12, gx - 0.8, top - 12, "CTAS")
    save(fig, "star_schema.png")


# ---------------------------------------------------------------------------
def ingestion_timeline():
    fig, ax = canvas(15, 6.2, "Ingestion workflow: when each source is fetched",
                     "EventBridge schedules (UTC) · one Lambda per source writes to raw/ · "
                     "Silver runs once a day after the last source and starts the Gold build")
    x0, x1 = 22, 142  # 00:00 .. 24:00
    sx = (x1 - x0) / 24

    def tx(h):
        return x0 + h * sx

    lanes = [("SLF", "daily 07:00 · 7-day window"), ("MeteoSwiss", "daily 08:00 · Jan 15 history refetch"),
             ("ENTSO-E", "daily 15:00 · yesterday → day after tomorrow"),
             ("SFOE", "Thursdays 06:00 · full snapshot"), ("World Bank", "5th of month 06:00 · full snapshot"),
             ("Silver → Gold", "daily 15:30 · Gold starts when Silver wrote rows")]
    events = {"SLF": [7], "MeteoSwiss": [8], "ENTSO-E": [15], "SFOE": [6], "World Bank": [6],
              "Silver → Gold": [15.5]}
    ytop = 48
    for i, (name, note) in enumerate(lanes):
        y = ytop - i * 7
        layer = "silver" if name.startswith("Silver") else "bronze"
        ax.text(3, y, name, fontsize=9, weight="bold", color=INK, va="center")
        ax.plot([x0, x1], [y, y], color="#e6e6e6", lw=1, zorder=0)
        for h in events[name]:
            fill, edge = LAYER[layer] if layer == "silver" else ("#fbece3", ORANGE)
            ax.add_patch(FancyBboxPatch((tx(h) - 1.2, y - 1.6), 2.4 if name != "Silver → Gold" else 6,
                                        3.2, boxstyle="round,pad=0,rounding_size=0.6",
                                        fc=edge, ec=edge))
            ax.text(tx(h) + (7.5 if name == "Silver → Gold" else 2.5), y, note, fontsize=7.6,
                    color=INK_2, va="center")
    # dependency arrows into Silver
    ys = ytop - 5 * 7
    for i in (0, 1, 2):
        y = ytop - i * 7
        h = events[lanes[i][0]][0]
        arrow(ax, tx(h), y - 1.8, tx(15.5) + 0.5, ys + 1.8, ls=":", rad=0.0, color="#b0b0b0")
    # axis
    for h in range(0, 25, 3):
        ax.text(tx(h), ytop - 41, f"{h:02d}:00", fontsize=7.5, color=INK_2, ha="center")
        ax.plot([tx(h), tx(h)], [ytop - 38.5, ytop + 3], color="#f0f0f0", lw=0.8, zorder=-1)
    ax.text(3, 4, "Weekly/monthly sources rewrite their full history on each run, so Silver and Gold are "
            "rebuilt daily. Overlapping windows + 'latest ingestion wins' absorb late corrections. "
            "Failed items → Lambda error → EventBridge async retry (safe: Bronze is append-only).",
            fontsize=7.6, color=INK_2)
    save(fig, "ingestion_timeline.png")


# ---------------------------------------------------------------------------
def transformation_flow():
    fig, ax = canvas(15, 5.4, "Transformation flow: from raw files to answers",
                     "Code in transformations/ and analysis/ · every arrow is automated except the "
                     "Python models (run by hand, results published with scripts/publish_results.py)")
    top, h = 40, 32
    cols = [
        ("bronze", "Bronze  raw/", ["XML · CSV · JSON · XLSX", "as delivered, append-only", "",
                                    "partitioned by source /", "dataset / ingest_date"]),
        ("code", "bronze_to_silver.py", ["1 parser per source", "→ UTC, resolution,", "   duration_minutes",
                                         "forward-fill ENTSO-E curves", "station → canton → region",
                                         "dedup on natural key", "   (latest ingestion wins)",
                                         "QC flags: missing, range,", "   step, persistence",
                                         "rows never dropped"]),
        ("silver", "Silver  clean/", ["9 Parquet tables", "Glue catalog + properties", "",
                                      "see data model figure"]),
        ("code", "silver_to_gold.sql", ["Athena CTAS, full rebuild", "ISO weeks (UTC, Monday)",
                                        "duration-weighted means", "use value unless its own", "   column is flagged",
                                        "anomalies vs. 1991–2020", "   per station → region",
                                        "premium = CH − neighbours", "8 checks, fail loudly"]),
        ("gold", "Gold  gold/", ["gold_dim_week", "gold_market_weekly", "gold_hydro_weekly", "",
                                 "4 views", "v_weekly_wide, …"]),
        ("code", "analysis/*.py", ["RQ1 OLS (Newey–West)", "RQ2 lagged forecast", "BQ2–BQ5, RQ1 validation",
                                   "RQ5 resolution switch", "", "publish_results.py", "→ gold/results/"]),
        ("use", "Power BI", ["Athena ODBC", "Import mode", "", "premium, hydrology,", "models, data lake status"]),
    ]
    w, gap = 17.2, 3.6
    x = 3
    for i, (layer, title, lines) in enumerate(cols):
        box(ax, x, top, w, h, layer, title, lines, title_size=9, line_size=7.3)
        if i < len(cols) - 1:
            arrow(ax, x + w + 0.3, top - h / 2, x + w + gap - 0.3, top - h / 2)
        x += w + gap
    labels = ["Silver Lambda, daily 15:30", "Gold Lambda, after Silver", "by hand, before reports"]
    for k, (i, lab) in enumerate(zip((1, 3, 5), labels)):
        cx = 3 + i * (w + gap) + w / 2
        ax.text(cx, top - h - 2.5, lab, fontsize=7.3, color=ORANGE, ha="center", va="top")
    save(fig, "transformation_flow.png")


if __name__ == "__main__":
    star_schema()
    ingestion_timeline()
    transformation_flow()
