"""Build docs/SwissEnergy_Final_Presentation_dashboard.pptx from the team deck,
with result charts taken from the Power BI dashboard PDF export.

usage: PPTX_SKILL_DIR=<pptx skill dir> python scripts/build_dashboard_deck.py exports/dashboard.pdf
needs: pymupdf, python-pptx, pillow, numpy, scipy
"""
import json, shutil, subprocess, sys, pathlib, copy
import pymupdf  # noqa: F401  (only to fail early if missing; rendering done below)
from PIL import Image
from pptx import Presentation
from pptx.util import Pt, Emu

ROOT = pathlib.Path(r"C:/Code Hub/Data_Lake_Systems/Energy_Data_Pipeline")
SRC = ROOT / "docs/SwissEnergy_Final_Presentation.pptx"
OUT = ROOT / "docs/SwissEnergy_Final_Presentation_dashboard.pptx"
SCR = ROOT / "exports/deck_build"; SCR.mkdir(parents=True, exist_ok=True)
CROPS = SCR / "crops"; CROPS.mkdir(exist_ok=True)
PAGES = ROOT / "Swissenergy_Visualization.Report/definition/pages"
import os
# folder containing scripts/add_slide.py (Anthropic pptx skill)
SKILL = pathlib.Path(os.environ.get("PPTX_SKILL_DIR", ""))
PDF = pathlib.Path(sys.argv[1])

# ---------- 1. render PDF pages and crop visuals ----------
ORDER = ["p1_premium", "p2_hydrology", "p3_rq1", "p3b_rq1_robustness", "p4_rq2",
         "p5_datalake", "p6_bq2", "p7_bq3", "p8_bq4", "p9_bq5"]
doc = pymupdf.open(PDF)
assert len(doc) == 10, len(doc)
renders = {}
for i, name in enumerate(ORDER):
    pix = doc[i].get_pixmap(dpi=216)              # 1476 pt -> ~4428 px wide
    f = SCR / f"pdf_{name}.png"; pix.save(f); renders[name] = Image.open(f).convert("RGB")

def canvas_box(img):
    """Report canvas = non-white bounding box of the export."""
    import numpy as np
    a = np.asarray(img).astype(int).sum(2) < 3 * 252
    ys = np.where(a.any(1))[0]; xs = np.where(a.any(0))[0]
    return xs.min(), ys.min(), xs.max() + 1, ys.max() + 1

def pos(page, visual):
    j = json.loads((PAGES / page / "visuals" / visual / "visual.json").read_text(encoding="utf-8"))["position"]
    return j["x"], j["y"], j["width"], j["height"]

def crop(page, visuals, name, pad=2):
    img = renders[page]
    x0, y0, x1, y1 = canvas_box(img)
    H = json.loads((PAGES / page / "page.json").read_text(encoding="utf-8"))["height"]
    sx, sy = (x1 - x0) / 1920, (y1 - y0) / H
    # The export does not scale y linearly, so snap each visual to its white card:
    # label connected pure-white regions and take the one that dominates the mapped box.
    import numpy as np
    from scipy import ndimage
    a = np.asarray(img).astype(int)
    white = (a.min(2) >= 254)
    lab, _ = ndimage.label(white)
    objs = ndimage.find_objects(lab)
    L = T = 10**9; R = B = 0
    for v in visuals:
        x, y, w, h = pos(page, v)
        bx0, by0 = int(x0 + x * sx), int(y0 + y * sy)
        bx1, by1 = int(x0 + (x + w) * sx), int(y0 + (y + h) * sy)
        ids, cnt = np.unique(lab[by0:by1, bx0:bx1], return_counts=True)
        cnt[ids == 0] = 0
        sl = objs[ids[cnt.argmax()] - 1]
        T, B = min(T, sl[0].start), max(B, sl[0].stop)
        L, R = min(L, sl[1].start), max(R, sl[1].stop)
    box = (L - pad, T - pad, R + pad, B + pad)
    f = CROPS / f"{name}.png"; img.crop(box).save(f)
    return f

IMG = {
    "month": crop("p1_premium", ["c_month"], "s03_month"),
    "effects": crop("p3_rq1", ["b_effects"], "s10_effects"),
    "robust": crop("p3b_rq1_robustness", ["b_reservoir", "b_snow", "b_gas"], "s11_robust"),
    "forecast": crop("p4_rq2", ["l_forecast"], "s12_forecast"),
    "mae": crop("p4_rq2", ["c_mae"], "s13_mae"),
    "band": crop("p7_bq3", ["l_band"], "s14_band"),
}

# ---------- 2. structure: copy deck, duplicate slide 12 after slide 13 ----------
pr = Presentation(SRC)
part12 = pr.slides[11].part.partname.split("/")[-1]
part13 = pr.slides[12].part.partname.split("/")[-1]
tmp = SCR / "deck_struct.pptx"
subprocess.run([sys.executable, str(SKILL / "scripts/add_slide.py"), str(SRC), part12,
                "--after", part13, "-o", str(tmp)], check=True)

pr = Presentation(tmp)
S = pr.slides
assert len(S) == 16

def shp(slide, name):
    m = [s for s in slide.shapes if s.name == name]
    assert len(m) == 1, (name, len(m)); return m[0]

def set_text(shape, *paras):
    """Replace text paragraph by paragraph, keeping the first run's formatting."""
    tf = shape.text_frame; ps = tf.paragraphs
    for i, txt in enumerate(paras):
        if i < len(ps):
            p = ps[i]
        else:
            new = copy.deepcopy(ps[-1]._p); ps[-1]._p.addnext(new); p = tf.paragraphs[i]
        runs = p.runs
        runs[0].text = txt
        for r in runs[1:]: r._r.getparent().remove(r._r)
    for p in tf.paragraphs[len(paras):]: p._p.getparent().remove(p._p)

def place(slide, pic_name, frame_name, img, area, alt, valign="middle"):
    """Swap the picture's image, fit it into area (x, y, w, h in pt), move its frame."""
    pic, frame = shp(slide, pic_name), shp(slide, frame_name)
    w_px, h_px = Image.open(img).size
    ax, ay, aw, ah = area
    scale = min(aw / w_px, ah / h_px); w, h = w_px * scale, h_px * scale
    x = ax + (aw - w) / 2
    y = ay + (ah - h) / 2 if valign == "middle" else ay
    _, rid = slide.part.get_or_add_image_part(str(img))
    old = pic._element.blipFill.blip.rEmbed
    pic._element.blipFill.blip.rEmbed = rid
    from lxml import etree
    if old != rid and f'"{old}"' not in etree.tostring(slide._element).decode():
        slide.part.drop_rel(old)
    pic.left, pic.top, pic.width, pic.height = Pt(x), Pt(y), Pt(w), Pt(h)
    pic._element.nvPicPr.cNvPr.set("descr", alt)
    frame.left, frame.top, frame.width, frame.height = Pt(x - 2.9), Pt(y - 2.9), Pt(w + 5.8), Pt(h + 5.8)

def notes(slide, text):
    slide.notes_slide.notes_text_frame.text = text

# ---------- 3. content ----------
# slide 3: seasonal pattern
place(S[2], "Picture 14", "Rectangle 13", IMG["month"], (39.6, 104, 572.4, 392),
      "Power BI dashboard, page 1: premium by month, 2015-2020 vs. 2021-2026")

# slide 10: effects chart full width, scatter removed
s = S[9]
for n in ["Picture 36", "Rectangle 35"]:
    e = shp(s, n)._element; e.getparent().remove(e)
place(s, "Picture 34", "Rectangle 33", IMG["effects"], (39.6, 188, 880.6, 262),
      "Power BI dashboard, page 3: effect on the premium per 1 SD, winter vs. summer")
n10 = s.notes_slide.notes_text_frame.text
notes(s, n10.replace(" On the right, you can see that emptier reservoirs push up the winter premium in BOTH low-gas and high-gas regimes.",
                     " The chart is page 3 of our dashboard: in summer the gas bar is close to zero, in winter it is the largest positive driver."))

# slide 11: robustness, three panels from dashboard page 4
place(S[10], "Picture 14", "Rectangle 13", IMG["robust"], (39.6, 99.4, 880.6, 248.4),
      "Power BI dashboard, page 4: winter effect per SD in each robustness specification")

# slide 12: forecast vs actual
place(S[11], "Picture 14", "Rectangle 13", IMG["forecast"], (39.6, 104, 579.6, 392),
      "Power BI dashboard, page 5: Swiss reservoir fill, forecast 13 weeks ahead vs. actual")

# slide 13: error by horizon and region
place(S[12], "Picture 14", "Rectangle 13", IMG["mae"], (54.6, 99.4, 850.6, 230.4),
      "Power BI dashboard, page 5: forecast error by horizon and region")

# slide 14 (new): this winter
s = S[13]
set_text(shp(s, "Rounded Rectangle 6"), "BUSINESS QUESTIONS  •  THIS WINTER")
set_text(shp(s, "TextBox 7"), "Winter 2026/27 Starts Below Every Year of the Last Decade")
set_text(shp(s, "TextBox 8"), "Dashboard pages 7–8 (BQ2, BQ3): Swiss reservoir fill on 23 Nov 2026 vs. the same week in 2016–2025, and the most similar past winters.")
place(s, "Picture 14", "Rectangle 13", IMG["band"], (39.6, 104, 579.6, 392),
      "Power BI dashboard, page 8: Swiss reservoir fill, last 52 weeks vs. the 10-year range")
set_text(shp(s, "TextBox 17"), "59.2 % full")
set_text(shp(s, "TextBox 18"), "Switzerland, Week of 23 Nov 2026")
set_text(shp(s, "TextBox 19"), "−12.3 pp vs. 10-year mean (71.5 %)  |  10-year min 61.3 %")
set_text(shp(s, "TextBox 22"), "54.1 % full")
set_text(shp(s, "TextBox 23"), "Graubünden: Largest Regional Gap")
set_text(shp(s, "TextBox 24"), "10-year min 64.5 %  |  Ticino also far below its range")
set_text(shp(s, "TextBox 27"), "+7 to +23 €/MWh")
set_text(shp(s, "TextBox 28"), "Premium in the 3 Most Similar Winters")
set_text(shp(s, "TextBox 29"), "2015/16 +6.8  |  2021/22 +23.0  |  2024/25 +15.8 (mean of 12 winters +8.1)")
set_text(shp(s, "TextBox 31"), "WHAT IT MEANS FOR THIS WINTER")
set_text(shp(s, "TextBox 32"), "Low reservoirs point to an above-average winter premium. The analogues match on hydrology only, so the gas price can still push it either way.")
notes(s, "Speaker: (to assign).\n"
      "To close the results, we apply both findings to the current winter, using pages 7 and 8 of the dashboard. "
      "In the week of 23 November 2026, Swiss reservoirs were 59.2% full: 12.3 percentage points below the 10-year mean "
      "and below the lowest value of the last ten years for that week. Graubünden is furthest below its range. "
      "The three past winters with the most similar hydrology had a premium of +6.8, +23.0 and +15.8 EUR/MWh, against +8.1 on average. "
      "The similarity uses hydrology only, so gas prices can still move this winter's premium up or down.")

# slide 15 (was 14): dashboard demo
s = S[14]
set_text(shp(s, "TextBox 17"), "Amazon Athena", "Views + gold_rq* / gold_bq*")
set_text(shp(s, "TextBox 23"), "Power BI Desktop", "Import Mode (10 Pages)")
cards = [("TextBox 26", "TextBox 27", "Rounded Rectangle 28",
          "Pages 1–2: Premium & Hydrology",
          "Weekly CH vs. DE / FR / IT_NORD prices and premium; snow, rain & reservoir anomalies per region.",
          "Source: v_weekly_wide, gold_hydro_weekly"),
         ("TextBox 31", "TextBox 32", "Rounded Rectangle 33",
          "Pages 3–4: RQ1 Drivers & Robustness",
          "Effect per 1 SD, summer vs. winter, with 95% CIs; the same effects in all 8 specifications.",
          "Source: gold_rq1_effects"),
         ("TextBox 36", "TextBox 37", "Rounded Rectangle 38",
          "Page 5: RQ2 Reservoir Forecast",
          "Forecast vs. actual by horizon (4/13/26 w) and region; error of all 4 models.",
          "Source: gold_rq2_predictions / scores"),
         ("TextBox 41", "TextBox 42", "Rounded Rectangle 43",
          "Page 6: Data Lake Health (RQ4)",
          "Silver/Gold row counts, freshness timestamps and QC flag rates per dataset.",
          "Source: v_pipeline_status"),
         ("TextBox 46", "TextBox 47", "Rounded Rectangle 48",
          "Pages 7–10: Business Questions",
          "Similar winters, reservoir fill vs. 10-year range, rain-to-reservoir lag, effect stability over time.",
          "Source: gold_bq2 … gold_bq5")]
for t, d, c, a, b, src in cards:
    set_text(shp(s, t), a); set_text(shp(s, d), b); set_text(shp(s, c), src)
n = s.notes_slide.notes_text_frame.text
notes(s, n.replace("across 5 pages", "across 10 pages"))

# footers n / 16
for i, sl in enumerate(S, 1):
    for sh in sl.shapes:
        if sh.has_text_frame and sh.text_frame.text.strip().endswith("/ 15"):
            set_text(sh, f"{i} / 16")

pr.save(OUT)
print("saved", OUT)
