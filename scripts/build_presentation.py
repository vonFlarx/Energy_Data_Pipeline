"""Build the final presentation deck (PowerPoint .pptx) for
'Snow, Water and the Swiss Winter Premium'.

Generates: docs/SwissEnergy_Final_Presentation.pptx (15 widescreen 16:9 slides)
Re-runnable anytime after refreshing charts in analysis/charts/ or docs/architecture/.

Usage:
    .venv/Scripts/python scripts/build_presentation.py
"""

from __future__ import annotations

import io
import math
from pathlib import Path

from PIL import Image, ImageDraw
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
ROOT = Path(__file__).resolve().parents[1]
CHARTS = ROOT / "analysis" / "charts"
ARCH_PNG = ROOT / "docs" / "architecture" / "architecture.png"
OUT_PPTX = ROOT / "docs" / "SwissEnergy_Final_Presentation.pptx"

# ---------------------------------------------------------------------------
# Design Tokens (harmonized with analysis/charts & architecture.png)
# ---------------------------------------------------------------------------
FONT = "Segoe UI"

NAVY = RGBColor(0x16, 0x20, 0x2E)       # Hero dark background / primary headings
INK = RGBColor(0x1F, 0x29, 0x37)        # Main body text
MUTED = RGBColor(0x5A, 0x65, 0x77)      # Secondary / captions
LIGHT_TEXT = RGBColor(0xCB, 0xD5, 0xE1) # Subtle text on dark slides
WHITE = RGBColor(0xFF, 0xFF, 0xFF)
BG_LIGHT = RGBColor(0xF8, 0xFA, 0xFC)   # Soft card fill
BG_ALT = RGBColor(0xF1, 0xF5, 0xF9)     # Alternating table row
BORDER = RGBColor(0xDF, 0xE5, 0xEC)     # Hairline border

ORANGE = RGBColor(0xF4, 0x72, 0x30)     # Primary accent (winter / weather / Swiss)
ORANGE_BG = RGBColor(0xFE, 0xF3, 0xEC)
BLUE = RGBColor(0x25, 0x7D, 0xE0)       # Secondary accent (hydro / reservoir / analytics)
BLUE_BG = RGBColor(0xEE, 0xF5, 0xFD)
TEAL = RGBColor(0x00, 0xA3, 0x83)       # Positive / chosen / skill
TEAL_BG = RGBColor(0xE8, 0xF8, 0xF4)
GOLD = RGBColor(0xC4, 0x9B, 0x2A)       # Gold layer
GOLD_BG = RGBColor(0xFB, 0xF6, 0xE2)
BRONZE = RGBColor(0xC8, 0x6A, 0x3B)     # Bronze layer
BRONZE_BG = RGBColor(0xFD, 0xF2, 0xEC)
SLATE = RGBColor(0x64, 0x74, 0x8B)      # Silver layer
SLATE_BG = RGBColor(0xED, 0xF1, 0xF5)
RED_SOFT = RGBColor(0xC0, 0x39, 0x2B)
RED_BG = RGBColor(0xFD, 0xED, 0xEC)
ICE_BLUE = RGBColor(0x7D, 0xC4, 0xF8)   # Crisp winter frost accent
WINTER_NAVY = RGBColor(0x12, 0x1D, 0x2D)

SLIDE_W = 13.333
SLIDE_H = 7.5
TOTAL_SLIDES = 15


# ---------------------------------------------------------------------------
# Winter Graphic Generators (antialiased RGBA PNGs in memory)
# ---------------------------------------------------------------------------
_FLAKE_CACHE: dict[tuple, bytes] = {}


def _snowflake_png(color_rgba: tuple[int, int, int, int], px: int = 256, rotation_deg: float = 0.0) -> bytes:
    """Render a crisp 6-branch geometric snowflake as a transparent PNG."""
    key = (color_rgba, px, round(rotation_deg, 1))
    if key in _FLAKE_CACHE:
        return _FLAKE_CACHE[key]

    s = px * 2  # 2x supersampling for clean anti-aliasing
    img = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    cx = cy = s / 2
    r = s * 0.42
    w_main = max(3, int(s * 0.028))
    w_twig = max(2, int(s * 0.020))

    for i in range(6):
        ang = math.radians(i * 60.0 + rotation_deg)
        dx, dy = math.cos(ang), math.sin(ang)
        # Main crystal arm
        x1, y1 = cx + dx * r, cy + dy * r
        draw.line([(cx, cy), (x1, y1)], fill=color_rgba, width=w_main)
        # Tip diamond
        tip_r = s * 0.018
        draw.ellipse([x1 - tip_r, y1 - tip_r, x1 + tip_r, y1 + tip_r], fill=color_rgba)

        # Two pairs of V-shaped branches along each arm
        for frac, blen in ((0.46, 0.22), (0.74, 0.16)):
            bx, by = cx + dx * (r * frac), cy + dy * (r * frac)
            for side in (-1, 1):
                bang = ang + side * math.radians(48)
                tx = bx + math.cos(bang) * (r * blen)
                ty = by + math.sin(bang) * (r * blen)
                draw.line([(bx, by), (tx, ty)], fill=color_rgba, width=w_twig)

    # Central hexagonal star
    hr = r * 0.16
    hex_pts = [
        (cx + math.cos(math.radians(i * 60 + 30 + rotation_deg)) * hr,
         cy + math.sin(math.radians(i * 60 + 30 + rotation_deg)) * hr)
        for i in range(6)
    ]
    draw.polygon(hex_pts, outline=color_rgba, width=w_twig)

    img = img.resize((px, px), Image.Resampling.LANCZOS)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    data = buf.getvalue()
    _FLAKE_CACHE[key] = data
    return data


def add_snowflake(
    slide,
    cx: float,
    cy: float,
    size_in: float,
    color_rgba: tuple[int, int, int, int],
    rotation_deg: float = 0.0,
):
    """Place a transparent snowflake centered at (cx, cy) inches."""
    data = _snowflake_png(color_rgba, px=220, rotation_deg=rotation_deg)
    slide.shapes.add_picture(
        io.BytesIO(data),
        Inches(cx - size_in / 2),
        Inches(cy - size_in / 2),
        width=Inches(size_in),
        height=Inches(size_in),
    )


def _alpine_silhouette_png(w_px: int = 1600, h_px: int = 240) -> bytes:
    """Subtle layered Swiss Alpine mountain silhouette for the title slide."""
    img = Image.new("RGBA", (w_px, h_px), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Back ridge (icy blue-slate, very faint)
    back = [
        (0, h_px), (0, 170), (140, 95), (270, 155), (430, 58), (580, 138),
        (740, 42), (910, 135), (1080, 68), (1240, 142), (1420, 82), (w_px, 145), (w_px, h_px),
    ]
    draw.polygon(back, fill=(125, 196, 248, 22))
    # Front ridge (slightly crisper winter silhouette)
    front = [
        (0, h_px), (0, 200), (190, 135), (340, 185), (520, 108), (690, 175),
        (860, 118), (1020, 180), (1210, 122), (1390, 172), (w_px, 130), (w_px, h_px),
    ]
    draw.polygon(front, fill=(255, 255, 255, 18))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Low-level XML & Styling Helpers
# ---------------------------------------------------------------------------
def set_cell_border(cell, color_hex: str = "DFE5EC", width_pt: float = 0.5):
    tcPr = cell._tc.get_or_add_tcPr()
    w_emu = str(int(width_pt * 12700))
    for edge in ("lnL", "lnR", "lnT", "lnB"):
        existing = tcPr.find(qn(f"a:{edge}"))
        if existing is not None:
            tcPr.remove(existing)
        ln = OxmlElement(f"a:{edge}")
        ln.set("w", w_emu)
        ln.set("cap", "flat")
        ln.set("cmpd", "sng")
        ln.set("algn", "ctr")
        solidFill = OxmlElement("a:solidFill")
        srgbClr = OxmlElement("a:srgbClr")
        srgbClr.set("val", color_hex)
        solidFill.append(srgbClr)
        ln.append(solidFill)
        tcPr.append(ln)


def set_cell_margins(cell, l=0.08, r=0.08, t=0.05, b=0.05):
    cell.margin_left = Inches(l)
    cell.margin_right = Inches(r)
    cell.margin_top = Inches(t)
    cell.margin_bottom = Inches(b)


def set_slide_bg(slide, color: RGBColor):
    fill = slide.background.fill
    fill.solid()
    fill.fore_color.rgb = color


def add_notes(slide, text: str):
    notes_slide = slide.notes_slide
    tf = notes_slide.notes_text_frame
    tf.text = text.strip()


def add_rect(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    fill_color: RGBColor | None = WHITE,
    border_color: RGBColor | None = None,
    border_pt: float = 0.75,
    rounded: bool = False,
):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if rounded else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(
        shape_type, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    if rounded:
        shp.adjustments[0] = 0.04
    if fill_color is not None:
        shp.fill.solid()
        shp.fill.fore_color.rgb = fill_color
    else:
        shp.fill.background()
    if border_color is not None:
        shp.line.color.rgb = border_color
        shp.line.width = Pt(border_pt)
    else:
        shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def add_textbox(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str = "",
    size: float = 11.5,
    color: RGBColor = INK,
    bold: bool = False,
    italic: bool = False,
    align=PP_ALIGN.LEFT,
    valign=MSO_ANCHOR.TOP,
    line_spacing: float = 1.15,
):
    tb = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tf = tb.text_frame
    tf.word_wrap = True
    tf.vertical_anchor = valign
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    if text:
        p = tf.paragraphs[0]
        p.alignment = align
        p.line_spacing = line_spacing
        r = p.add_run()
        r.text = text
        r.font.name = FONT
        r.font.size = Pt(size)
        r.font.color.rgb = color
        r.font.bold = bold
        r.font.italic = italic
    return tb


def add_bullets(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    items: list[tuple[str, str]],
    size: float = 10.5,
    color: RGBColor = INK,
    lead_color: RGBColor | None = None,
    space_after: float = 5.0,
    bullet_char: str = "• ",
    line_spacing: float = 1.15,
):
    """Add rich bullet list where each item is (bold_lead, body_text)."""
    tb = slide.shapes.add_textbox(
        Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = Inches(0.02)
    tf.margin_right = Inches(0.02)
    tf.margin_top = Inches(0.02)
    tf.margin_bottom = Inches(0.02)
    for idx, (lead, body) in enumerate(items):
        p = tf.paragraphs[0] if idx == 0 else tf.add_paragraph()
        p.space_after = Pt(space_after)
        p.line_spacing = line_spacing
        if bullet_char:
            rb = p.add_run()
            rb.text = bullet_char
            rb.font.name = FONT
            rb.font.size = Pt(size)
            rb.font.bold = True
            rb.font.color.rgb = lead_color or ORANGE
        if lead:
            rl = p.add_run()
            rl.text = lead + (" " if body else "")
            rl.font.name = FONT
            rl.font.size = Pt(size)
            rl.font.bold = True
            rl.font.color.rgb = lead_color or INK
        if body:
            rt = p.add_run()
            rt.text = body
            rt.font.name = FONT
            rt.font.size = Pt(size)
            rt.font.color.rgb = color
    return tb


def add_image_fit(
    slide,
    img_path: Path,
    left: float,
    top: float,
    max_w: float,
    max_h: float,
    border: bool = True,
):
    """Insert image preserving aspect ratio, centered inside (left, top, max_w, max_h)."""
    with Image.open(img_path) as im:
        iw, ih = im.size
    ratio = iw / ih
    box_ratio = max_w / max_h
    if ratio > box_ratio:
        w = max_w
        h = max_w / ratio
    else:
        h = max_h
        w = max_h * ratio
    x = left + (max_w - w) / 2
    y = top + (max_h - h) / 2
    if border:
        add_rect(
            slide,
            x - 0.04,
            y - 0.04,
            w + 0.08,
            h + 0.08,
            fill_color=WHITE,
            border_color=BORDER,
            border_pt=0.75,
            rounded=False,
        )
    slide.shapes.add_picture(str(img_path), Inches(x), Inches(y), width=Inches(w), height=Inches(h))
    return x, y, w, h


def add_pill(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    text: str,
    bg_color: RGBColor,
    text_color: RGBColor,
    size: float = 8.5,
):
    shp = slide.shapes.add_shape(
        MSO_SHAPE.ROUNDED_RECTANGLE,
        Inches(left),
        Inches(top),
        Inches(width),
        Inches(height),
    )
    shp.adjustments[0] = 0.45
    shp.fill.solid()
    shp.fill.fore_color.rgb = bg_color
    shp.line.fill.background()
    shp.shadow.inherit = False
    tf = shp.text_frame
    tf.word_wrap = False
    tf.vertical_anchor = MSO_ANCHOR.MIDDLE
    tf.margin_left = Inches(0.06)
    tf.margin_right = Inches(0.06)
    tf.margin_top = Inches(0.01)
    tf.margin_bottom = Inches(0.01)
    p = tf.paragraphs[0]
    p.alignment = PP_ALIGN.CENTER
    r = p.add_run()
    r.text = text
    r.font.name = FONT
    r.font.size = Pt(size)
    r.font.bold = True
    r.font.color.rgb = text_color
    return shp


def add_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    title: str = "",
    accent: RGBColor | None = None,
    fill: RGBColor = WHITE,
    border: RGBColor = BORDER,
    title_size: float = 12.0,
):
    add_rect(
        slide,
        left,
        top,
        width,
        height,
        fill_color=fill,
        border_color=border,
        border_pt=0.75,
        rounded=True,
    )
    if accent is not None:
        add_rect(slide, left + 0.02, top + 0.02, width - 0.04, 0.06, fill_color=accent)
    if title:
        add_textbox(
            slide,
            left + 0.16,
            top + (0.14 if accent else 0.10),
            width - 0.32,
            0.34,
            title,
            size=title_size,
            color=NAVY,
            bold=True,
        )


def add_kpi_card(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    value: str,
    label: str,
    sub: str = "",
    accent: RGBColor = ORANGE,
    dark: bool = False,
):
    bg = RGBColor(0x1E, 0x2B, 0x3C) if dark else WHITE
    bdr = RGBColor(0x31, 0x41, 0x55) if dark else BORDER
    add_rect(slide, left, top, width, height, fill_color=bg, border_color=bdr, rounded=True)
    add_rect(slide, left + 0.02, top + 0.02, 0.07, height - 0.04, fill_color=accent)
    add_textbox(
        slide,
        left + 0.18,
        top + 0.08,
        width - 0.24,
        0.42,
        value,
        size=21,
        color=WHITE if dark else accent,
        bold=True,
    )
    add_textbox(
        slide,
        left + 0.18,
        top + 0.48,
        width - 0.24,
        0.28,
        label,
        size=10.0,
        color=LIGHT_TEXT if dark else NAVY,
        bold=True,
    )
    if sub:
        add_textbox(
            slide,
            left + 0.18,
            top + 0.72,
            width - 0.24,
            0.26,
            sub,
            size=8.8,
            color=RGBColor(0x94, 0xA3, 0xB8) if dark else MUTED,
        )


def add_header_footer(
    slide,
    slide_num: int,
    section: str,
    title: str,
    subtitle: str,
    section_bg: RGBColor = ORANGE_BG,
    section_fg: RGBColor = ORANGE,
):
    set_slide_bg(slide, WHITE)
    # Dual-tone winter top accent bar (Deep Navy + Icy Frost Blue)
    add_rect(slide, 0, 0, SLIDE_W, 0.055, fill_color=NAVY)
    add_rect(slide, 0, 0.055, SLIDE_W, 0.025, fill_color=ICE_BLUE)
    # Subtle frosty snowflakes in the far top-right header margin (clear of titles)
    add_snowflake(slide, 12.48, 0.56, 0.52, (37, 125, 224, 34), rotation_deg=15)
    add_snowflake(slide, 11.96, 0.34, 0.28, (125, 196, 248, 55), rotation_deg=0)
    add_snowflake(slide, 12.14, 0.88, 0.24, (37, 125, 224, 28), rotation_deg=30)
    # Section pill
    pill_w = max(1.3, len(section) * 0.085 + 0.35)
    add_pill(slide, 0.55, 0.22, pill_w, 0.25, section.upper(), section_bg, section_fg, size=8.0)
    # Title (capped width so it never touches corner snowflakes)
    add_textbox(slide, 0.55, 0.49, 11.2, 0.44, title, size=21.5, color=NAVY, bold=True)
    # Subtitle
    add_textbox(slide, 0.55, 0.91, 11.3, 0.32, subtitle, size=11.0, color=MUTED)
    # Divider
    add_rect(slide, 0.55, 1.26, 12.23, 0.015, fill_color=BORDER)
    # Footer line & text
    add_rect(slide, 0.55, 7.08, 12.23, 0.01, fill_color=BORDER)
    add_textbox(
        slide,
        0.55,
        7.12,
        8.8,
        0.26,
        "❄  Snow, Water & the Swiss Winter Premium  |  HSLU Data Lake Systems  |  Max, Stefan, Florian",
        size=8.5,
        color=MUTED,
    )
    add_textbox(
        slide,
        11.2,
        7.12,
        1.58,
        0.26,
        f"{slide_num} / {TOTAL_SLIDES}",
        size=8.5,
        color=MUTED,
        bold=True,
        align=PP_ALIGN.RIGHT,
    )


def add_styled_table(
    slide,
    left: float,
    top: float,
    width: float,
    height: float,
    headers: list[str],
    rows: list[list[str]],
    col_widths: list[float],
    font_size: float = 9.5,
    header_size: float = 9.5,
    alignments: list | None = None,
    highlight_cells: dict[tuple[int, int], tuple[RGBColor, RGBColor, bool]] | None = None,
):
    n_rows = len(rows) + 1
    n_cols = len(headers)
    tbl_shape = slide.shapes.add_table(
        n_rows, n_cols, Inches(left), Inches(top), Inches(width), Inches(height)
    )
    tbl = tbl_shape.table
    for ci, cw in enumerate(col_widths):
        tbl.columns[ci].width = Inches(cw)

    # Header row
    for ci, h in enumerate(headers):
        cell = tbl.cell(0, ci)
        cell.fill.solid()
        cell.fill.fore_color.rgb = NAVY
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        set_cell_margins(cell, 0.08, 0.08, 0.05, 0.05)
        set_cell_border(cell, "16202E", 0.5)
        p = cell.text_frame.paragraphs[0]
        p.alignment = alignments[ci] if alignments else PP_ALIGN.LEFT
        r = p.add_run()
        r.text = h
        r.font.name = FONT
        r.font.size = Pt(header_size)
        r.font.bold = True
        r.font.color.rgb = WHITE

    # Data rows
    highlight_cells = highlight_cells or {}
    for ri, row in enumerate(rows):
        bg_default = WHITE if ri % 2 == 0 else BG_LIGHT
        for ci, val in enumerate(row):
            cell = tbl.cell(ri + 1, ci)
            bg, fg, is_bold = highlight_cells.get((ri, ci), (bg_default, INK, ci == 0))
            cell.fill.solid()
            cell.fill.fore_color.rgb = bg
            cell.vertical_anchor = MSO_ANCHOR.MIDDLE
            set_cell_margins(cell, 0.08, 0.08, 0.04, 0.04)
            set_cell_border(cell, "DFE5EC", 0.5)
            p = cell.text_frame.paragraphs[0]
            p.alignment = alignments[ci] if alignments else PP_ALIGN.LEFT
            p.line_spacing = 1.08
            r = p.add_run()
            r.text = val
            r.font.name = FONT
            r.font.size = Pt(font_size)
            r.font.bold = is_bold
            r.font.color.rgb = fg
    return tbl_shape


# ---------------------------------------------------------------------------
# Slide Builders
# ---------------------------------------------------------------------------
def build_slide_01_title(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    set_slide_bg(slide, WINTER_NAVY)

    # Geometric accents on the right
    add_rect(slide, 0, 0, 0.18, SLIDE_H, fill_color=ORANGE)
    add_rect(slide, 9.8, 0, 3.533, SLIDE_H, fill_color=RGBColor(0x18, 0x26, 0x38))
    add_rect(slide, 9.8, 0, 0.04, SLIDE_H, fill_color=ICE_BLUE)

    # Subtle Alpine mountain silhouette along the bottom of the main hero canvas
    alpine = _alpine_silhouette_png()
    slide.shapes.add_picture(io.BytesIO(alpine), Inches(0.18), Inches(5.85), width=Inches(9.62), height=Inches(1.65))

    # Tasteful drifting winter snowflakes in the dark sky (behind/around text, low alpha)
    hero_flakes = [
        (8.65, 1.05, 1.15, (186, 224, 255, 42), 15),
        (7.55, 0.62, 0.52, (255, 255, 255, 36), 0),
        (9.25, 2.35, 0.68, (125, 196, 248, 38), 30),
        (8.15, 2.75, 0.36, (255, 255, 255, 32), 10),
        (6.45, 1.25, 0.34, (186, 224, 255, 28), 22),
        (9.10, 4.45, 0.85, (186, 224, 255, 30), 18),
        (7.90, 4.85, 0.40, (255, 255, 255, 28), 5),
        (0.55, 4.95, 0.42, (125, 196, 248, 28), 25),
        (12.95, 0.42, 0.55, (186, 224, 255, 34), 12),
        (10.05, 7.12, 0.48, (255, 255, 255, 26), 20),
    ]
    for fx, fy, fsize, fcol, frot in hero_flakes:
        add_snowflake(slide, fx, fy, fsize, fcol, rotation_deg=frot)

    # Tag pill
    add_pill(
        slide,
        0.75,
        0.75,
        3.95,
        0.34,
        "❄  HSLU  •  DATA LAKE SYSTEMS  •  FINAL PRESENTATION",
        RGBColor(0x21, 0x33, 0x4A),
        ICE_BLUE,
        size=8.6,
    )

    # Main Title
    add_textbox(
        slide,
        0.75,
        1.35,
        8.7,
        1.55,
        "Snow, Water & the\nSwiss Winter Premium",
        size=40,
        color=WHITE,
        bold=True,
        line_spacing=1.08,
    )

    # Subtitle
    add_textbox(
        slide,
        0.75,
        3.15,
        8.5,
        0.85,
        "An automated AWS Medallion Data Lake and econometric framework quantifying how Alpine hydrology and European gas drive Swiss electricity spot prices.",
        size=14.5,
        color=LIGHT_TEXT,
        line_spacing=1.28,
    )

    # Team & Date
    add_rect(slide, 0.75, 4.25, 4.2, 0.02, fill_color=ORANGE)
    add_textbox(
        slide,
        0.75,
        4.42,
        8.0,
        0.45,
        "Team: Max, Stefan, Florian   |   December 2026   |   AWS Account DLDW_202616 (us-east-1)",
        size=11.0,
        color=RGBColor(0x94, 0xA3, 0xB8),
    )

    # Right column: vertical stack of 4 KPIs
    kpis = [
        ("5 Sources", "Automated Ingestion", "ENTSO-E, MeteoSwiss, SLF, SFOE, World Bank", ORANGE),
        ("7.36M+ Rows", "Silver Parquet Lake", "1991–2026 history, UTC, flagged & deduped", BLUE),
        ("~$1 / month", "Serverless AWS Cost", "S3 + Lambda + Athena CTAS (vs. $100+ clusters)", TEAL),
        ("43% R²", "Winter Premium Explained", "Hydrology +8.5% incr. R² vs. Gas +5.9%", GOLD),
    ]
    for i, (val, lbl, sub, acc) in enumerate(kpis):
        add_kpi_card(slide, 10.15, 0.75 + i * 1.55, 2.85, 1.32, val, lbl, sub, accent=acc, dark=True)

    # Bottom architecture strip on left
    stages = [
        ("1. INGEST", "5 EventBridge Lambdas"),
        ("2. BRONZE", "Append-only S3 Raw"),
        ("3. SILVER", "Parquet + Automated QC"),
        ("4. GOLD", "Weekly Star Schema"),
        ("5. INSIGHTS", "OLS, Forecast & Power BI"),
    ]
    for i, (st, desc) in enumerate(stages):
        x = 0.75 + i * 1.75
        add_rect(
            slide,
            x,
            5.55,
            1.62,
            1.15,
            fill_color=RGBColor(0x1E, 0x2B, 0x3C),
            border_color=RGBColor(0x31, 0x41, 0x55),
            rounded=True,
        )
        add_textbox(slide, x + 0.1, 5.68, 1.42, 0.28, st, size=9.0, color=ORANGE, bold=True)
        add_textbox(slide, x + 0.1, 5.98, 1.42, 0.62, desc, size=9.5, color=LIGHT_TEXT)

    add_notes(
        slide,
        "Speaker: Florian (Slides 1–6).\n"
        "Welcome everyone. Today we present 'Snow, Water and the Swiss Winter Premium' — an end-to-end serverless AWS data lake "
        "built to quantify how Swiss hydrology (snowpack, precipitation, reservoir levels) versus European gas prices drive the "
        "Swiss winter electricity price premium. We will walk through the project overview, justify our architectural and modeling "
        "methodology against alternatives, present our RQ1/RQ2 findings, and finish with a live Power BI demo.",
    )


def build_slide_02_overview_rqs(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        2,
        "Project Overview",
        "Project Scope & Four Research Questions",
        "Combining data engineering (RQ3–RQ4) with empirical energy economics (RQ1–RQ2) in one reproducible pipeline.",
        BLUE_BG,
        BLUE,
    )

    # Left: Executive summary card
    add_card(slide, 0.55, 1.45, 4.35, 5.42, "Why This Project Matters", accent=NAVY, fill=BG_LIGHT)
    add_bullets(
        slide,
        0.72,
        1.98,
        4.0,
        3.2,
        [
            ("Swiss Power Paradox:", "Hydropower provides ~60% of Swiss electricity, creating summer surpluses and winter import dependence."),
            ("Core Question:", "When winter spot prices exceed Germany, France & Italy, how much is Alpine hydro scarcity vs. European TTF gas?"),
            ("Engineering Challenge:", "Market, weather, snow, reservoir, and commodity feeds arrive in 4 formats, 4 cadences, and changing schemas."),
            ("Our Deliverable:", "A fully automated, ~$1/mo AWS Medallion lake feeding both econometric models and a Power BI dashboard."),
        ],
        size=10.5,
        space_after=8.5,
    )
    # Bottom callout inside left card
    add_rect(slide, 0.72, 5.55, 4.0, 1.12, fill_color=NAVY, rounded=True)
    add_textbox(slide, 0.88, 5.65, 3.7, 0.25, "METHODOLOGICAL PRINCIPLE", size=8.5, color=ORANGE, bold=True)
    add_textbox(
        slide,
        0.88,
        5.92,
        3.7,
        0.65,
        "Every design choice—from serverless Athena CTAS to Newey-West OLS—was selected for transparency, reproducibility, and cost discipline.",
        size=9.5,
        color=WHITE,
    )

    # Right: 2x2 Research Question Grid
    rqs = [
        (
            "RQ1  •  PRICE DRIVERS",
            "What drives the Swiss winter premium?",
            "OLS with winter interactions & Newey-West SE on 620 weeks (2015–2026).",
            "Result: +1 SD fill = −3.28 €/MWh; +1 SD snow = −2.10 €/MWh; +1 SD gas = +5.87 €/MWh (R² = 43%).",
            ORANGE,
            ORANGE_BG,
        ),
        (
            "RQ2  •  RESERVOIR FORECAST",
            "Can early weather & snow forecast reservoirs?",
            "Direct lagged OLS at h = 4, 13, 26 weeks (train 2015–23, out-of-sample test 2024–26).",
            "Result: 13w MAE 4.6 pp (+33% vs. climatology); weather adds +8% to +19% over reservoir-only.",
            BLUE,
            BLUE_BG,
        ),
        (
            "RQ3  •  DATA LAKE ARCHITECTURE",
            "How to unify 5 heterogeneous sources reliably?",
            "Serverless AWS Medallion (Bronze → Silver → Gold Star Schema) on S3, Lambda, Glue & Athena.",
            "Result: Daily automated pipeline, full rebuildability from Bronze, 40 s Gold refresh at ~$1/mo.",
            GOLD,
            GOLD_BG,
        ),
        (
            "RQ4  •  AUTOMATED DATA QUALITY",
            "How to ensure trust without distorting data?",
            "Two-stage QC: Silver flags (range, step, persistence, missing) without dropping; Gold filters + 8 checks.",
            "Result: Caught −97 cm snow sensor errors, kept real market spikes, alerted on SFOE URL move.",
            TEAL,
            TEAL_BG,
        ),
    ]
    for idx, (tag, q, method, res, acc, bg) in enumerate(rqs):
        col = idx % 2
        row = idx // 2
        x = 5.15 + col * 3.88
        y = 1.45 + row * 2.78
        add_card(slide, x, y, 3.72, 2.62, "", accent=acc, fill=WHITE)
        add_pill(slide, x + 0.16, y + 0.18, 2.35, 0.24, tag, bg, acc, size=8.0)
        add_textbox(slide, x + 0.16, y + 0.48, 3.40, 0.48, q, size=12.0, color=NAVY, bold=True)
        add_textbox(slide, x + 0.16, y + 0.98, 3.40, 0.65, method, size=9.8, color=MUTED)
        add_rect(slide, x + 0.16, y + 1.68, 3.40, 0.80, fill_color=bg, rounded=True)
        add_textbox(slide, x + 0.24, y + 1.74, 3.24, 0.68, res, size=9.3, color=INK, bold=True)

    add_notes(
        slide,
        "Speaker: Florian.\n"
        "This slide frames our entire project. We tackle two domain research questions (RQ1 on winter premium drivers, RQ2 on "
        "forecasting reservoir fill levels) supported by two data-engineering research questions (RQ3 on building a serverless "
        "Medallion lake, RQ4 on automated non-destructive data quality).",
    )


def build_slide_03_phenomenon(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        3,
        "Problem Motivation",
        "The Swiss Winter Premium Has Nearly Tripled Since 2021",
        "Switzerland exports cheap hydro surplus in summer (discount) and imports costly power in winter (premium vs. DE, FR, IT_NORD).",
        ORANGE_BG,
        ORANGE,
    )

    # Left: Chart
    add_image_fit(slide, CHARTS / "rq1_premium_by_month.png", 0.55, 1.45, 7.95, 5.42, border=True)

    # Right: Interpretation & KPIs
    add_kpi_card(
        slide, 8.75, 1.45, 4.03, 1.12, "+12 to +17 €/MWh", "Winter Peak Premium (2021–2026)",
        "vs. +3 to +6.5 €/MWh in 2015–2020 (Oct–Mar)", accent=ORANGE
    )
    add_kpi_card(
        slide, 8.75, 2.72, 4.03, 1.12, "−5 to −10 €/MWh", "Summer Hydro Discount (Jun–Aug)",
        "Alpine snowmelt + solar push CH below neighbours", accent=BLUE
    )

    add_card(slide, 8.75, 4.00, 4.03, 2.87, "Why Disentangle Hydrology vs. Gas?", accent=NAVY, fill=BG_LIGHT)
    add_bullets(
        slide,
        8.92,
        4.52,
        3.70,
        2.25,
        [
            ("Structural Seasonality:", "Reservoirs peak in Sep (~85%) and drain to ~15% by Apr, making winter supply sensitive to snow & rain anomalies."),
            ("External Price Shock:", "Post-2021 European gas spikes widened cross-border spreads, masking local hydro effects."),
            ("Decision Relevance:", "Quantifying both drivers separates domestic hydro risk from imported fuel risk."),
        ],
        size=9.8,
        space_after=6.5,
    )

    add_notes(
        slide,
        "Speaker: Florian.\n"
        "Here is the empirical phenomenon motivating our work. Plotting the weekly Swiss day-ahead price minus the mean of "
        "Germany, France, and Northern Italy shows a sharp seasonal swing: a summer discount during Alpine snowmelt, flipping "
        "to a winter premium from October to March. Since 2021, this winter peak jumped from ~6 EUR/MWh to ~17 EUR/MWh in November. "
        "Our goal is to separate how much of this is Swiss hydrology versus European gas prices.",
    )


def build_slide_04_sources(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        4,
        "Data Landscape",
        "Five Public Sources Across Markets, Weather, Snow & Reservoirs",
        "100% open/public data backfilled to 1991–2015, ingested automatically into append-only Bronze storage.",
        BLUE_BG,
        BLUE,
    )

    headers = ["Source", "Domain & Coverage", "Format / Access", "Schedule (UTC)", "History", "Silver Rows"]
    rows = [
        [
            "ENTSO-E\nTransparency",
            "Day-ahead prices (CH, DE_LU/DE_AT_LU, FR, IT_NORD); CH load & generation by type",
            "XML\n(Security token)",
            "Daily 15:00",
            "2015 → today",
            "1,531,629\n(3 tables)",
        ],
        [
            "MeteoSwiss\nOpen Data",
            "Daily temp, precip, snow depth, radiation, humidity (~158 SMN + ~142 precip stations)",
            "CSV (;)\nOpen, no key",
            "Daily 08:00\n+ Jan 15 hist.",
            "1991 → today",
            "3,530,662\n(+300 meta)",
        ],
        [
            "SLF\n(IMIS + Plots)",
            "Alpine daily snow depth (HS) & 24h new snow (HN_1D) across ~307 high-altitude stations",
            "JSON (API) /\nCSV (history)",
            "Daily 07:00\n(7-day window)",
            "1991 → today",
            "2,239,492\n(+307 meta)",
        ],
        [
            "SFOE / BFE\n(ogd17)",
            "Weekly hydro reservoir fill (GWh, capacity, %) for Wallis, GR, Tessin, UebrigCH, TotalCH",
            "CSV\nOpen, no key",
            "Weekly\nThu 06:00",
            "2000 → today",
            "7,020",
        ],
        [
            "World Bank\nPink Sheet",
            "Monthly European gas (TTF, USD/mmbtu), US gas & coal commodity controls",
            "XLSX\n(Dynamic URL)",
            "Monthly\n5th 06:00",
            "1960 → today",
            "50,977",
        ],
    ]
    col_w = [1.55, 4.18, 1.55, 1.65, 1.50, 1.80]
    aligns = [PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.LEFT, PP_ALIGN.RIGHT]
    add_styled_table(slide, 0.55, 1.45, 12.23, 4.15, headers, rows, col_w, font_size=9.6, alignments=aligns)

    # Bottom 3 engineering challenge callouts
    challenges = [
        (
            "4 Native Formats & Mixed Cadences",
            "XML (15-min/60-min), CSV (daily/weekly), JSON (7-day rolling), XLSX (monthly) — preserved byte-for-byte in Bronze.",
            BRONZE,
        ),
        (
            "Dynamic External Endpoints",
            "World Bank changes XLSX URLs every release → automated HTML link discovery. SFOE moved host in autumn 2026 → caught by stale-data alert.",
            ORANGE,
        ),
        (
            "Station-to-Region Mapping",
            "All 607 MeteoSwiss & SLF stations mapped via canton → SFOE reservoir regions (VS, GR, TI, UebrigCH) for regional alignment.",
            BLUE,
        ),
    ]
    for i, (t, body, acc) in enumerate(challenges):
        x = 0.55 + i * 4.15
        add_card(slide, x, 5.78, 3.93, 1.15, t, accent=acc, fill=BG_LIGHT, title_size=10.5)
        add_textbox(slide, x + 0.16, 6.18, 3.62, 0.68, body, size=9.2, color=MUTED)

    add_notes(
        slide,
        "Speaker: Florian.\n"
        "Our data lake integrates five public sources totaling over 7.36 million Silver rows as of late November 2026. "
        "Notice the heterogeneity: 15-minute XML electricity market feeds, 300+ daily weather stations, 307 alpine snow stations, "
        "weekly reservoir stocks, and monthly World Bank gas prices. Every source has its own EventBridge schedule and handles "
        "real-world quirks like World Bank's rotating URLs and MeteoSwiss's annual recent-to-historical rollover.",
    )


def build_slide_05_architecture(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        5,
        "System Architecture (RQ3)",
        "End-to-End Serverless Medallion Data Lake on AWS",
        "Event-driven S3 + Lambda + Glue + Athena pipeline: fully automated daily refresh, zero idle infrastructure, ~$1/month.",
        GOLD_BG,
        GOLD,
    )

    # Full-width architecture diagram
    add_image_fit(slide, ARCH_PNG, 0.55, 1.38, 12.23, 4.78, border=True)

    # Bottom 4 architectural pillars
    pillars = [
        ("Append-Only Bronze", "Original XML/CSV/JSON/XLSX with ingest_date; Silver & Gold are 100% rebuildable.", BRONZE),
        ("Event-Driven Chain", "Daily Silver (15:30 UTC) async-triggers Gold Athena CTAS (~40 s) + 8 quality checks.", SLATE),
        ("IaC & Zero Keys", "Idempotent scripts/deploy_lambdas.py, AWS SSO login, least-privilege IAM per layer.", BLUE),
        ("Ultra-Low Cost", "~$1/month run rate (well inside $400 budget) — no RDS, EC2, NAT, or Glue Spark.", TEAL),
    ]
    for i, (t, d, acc) in enumerate(pillars):
        x = 0.55 + i * 3.11
        add_card(slide, x, 6.26, 2.91, 0.75, "", accent=acc, fill=BG_LIGHT)
        add_textbox(slide, x + 0.12, 6.33, 2.68, 0.22, t, size=9.5, color=NAVY, bold=True)
        add_textbox(slide, x + 0.12, 6.55, 2.68, 0.42, d, size=8.2, color=MUTED, line_spacing=1.08)

    add_notes(
        slide,
        "Speaker: Florian.\n"
        "Here is our production AWS architecture in us-east-1. Five lightweight Python 3.12 Lambdas (stdlib + boto3 only) land "
        "raw files append-only into S3 Bronze. At 15:30 UTC, the Silver Lambda parses, normalizes to UTC, deduplicates, runs QC "
        "flags, and writes Parquet registered in Glue. Whenever Silver writes rows, it asynchronously triggers the Gold Lambda, "
        "which executes Athena CTAS queries in ~40 seconds and runs 8 automated integrity checks. Both our Python models and Power BI "
        "read directly from Athena.",
    )


def build_slide_06_arch_justification(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        6,
        "Methodology Justification  •  Engineering",
        "Architecture Trade-offs: Why Serverless Medallion Over Alternatives",
        "Every stack component was evaluated against heavier enterprise alternatives on cost, data volume, and rebuildability.",
        TEAL_BG,
        TEAL,
    )

    headers = ["Design Dimension", "Our Choice (Implemented)", "Alternative Considered", "Justification & Evidence"]
    rows = [
        [
            "Compute &\nTransformation",
            "AWS Lambda (3 GB) +\nAthena CTAS (SQL)",
            "AWS Glue Spark ETL /\nEMR / EC2 Cluster",
            "7.36M rows fit comfortably in batched Lambda (~100 s rebuild) & 40 s Athena CTAS. Cost ~$1/mo vs. $50–200+/mo; zero cluster startup overhead.",
        ],
        [
            "Storage &\nLake Layout",
            "S3 Medallion\n(Raw → Parquet → Star)",
            "Direct-to-RDBMS\n(Amazon RDS / Postgres)",
            "Append-only Bronze lets us fix parser bugs (e.g. ENTSO-E A03 curves, 15-min switch) & rebuild Silver/Gold cleanly without re-fetching APIs.",
        ],
        [
            "Analytics\nServing Layer",
            "Materialized Gold\nWeekly Star Schema",
            "Ad-hoc Views directly\non Silver tables",
            "Time-weighted energy means & 30-year station anomalies are heavy SQL; pre-computing once guarantees fast Power BI refresh & identical inputs for RQ1/RQ2.",
        ],
        [
            "Orchestration\n& Scheduling",
            "EventBridge Rules +\nAsync Lambda Chain",
            "Managed Airflow (MWAA)\nor Step Functions",
            "5 independent source cadences + 1 linear Silver→Gold trigger need no complex DAG engine; MWAA alone would consume the entire $400 budget.",
        ],
        [
            "Deployment &\nGovernance",
            "Python boto3 IaC +\nAWS SSO (No Keys)",
            "Manual AWS Console +\nStatic IAM Access Keys",
            "Single-command idempotent deploy (deploy_lambdas.py), least-privilege roles per layer, ENTSO-E token masked in logs & never committed.",
        ],
    ]
    col_w = [1.80, 2.55, 2.45, 5.43]
    hi = {(r, 1): (TEAL_BG, NAVY, True) for r in range(len(rows))}
    add_styled_table(
        slide, 0.55, 1.45, 12.23, 4.70, headers, rows, col_w, font_size=9.5, header_size=9.8, highlight_cells=hi
    )

    # Bottom takeaway banner
    add_rect(slide, 0.55, 6.28, 12.23, 0.65, fill_color=NAVY, rounded=True)
    add_textbox(
        slide,
        0.78,
        6.39,
        11.8,
        0.42,
        "Right-Sizing Principle:  Spark & Airflow solve terabyte/DAG scale — at 7.4M rows and a $400 budget, S3 + Lambda + Athena delivers production-grade reliability at 1% of the cost.",
        size=10.8,
        color=WHITE,
        bold=True,
    )

    add_notes(
        slide,
        "Speaker: Florian.\n"
        "A key question in any Data Lake project is: why this stack and not Spark, RDS, or Airflow? "
        "We benchmarked our actual workload: 7.4 million rows. Batched Lambda rebuilds MeteoSwiss in 100 seconds and Athena CTAS "
        "rebuilds Gold in 40 seconds for roughly $1/month. Using Glue Spark or Managed Airflow would add massive idle cost and "
        "complexity without speed gains at this scale. Meanwhile, keeping an append-only S3 Bronze layer paid off repeatedly when "
        "we discovered ENTSO-E compressed curves and the 15-minute resolution switch—we rebuilt Silver from Bronze in minutes.",
    )


def build_slide_07_data_quality(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        7,
        "Data Quality (RQ4)",
        "Non-Destructive QC: Silver Flags Everything, Gold Decides",
        "Preserving raw integrity in Silver while enforcing domain-specific filtering and 8 automated assertions in Gold.",
        TEAL_BG,
        TEAL,
    )

    # Left: Methodology comparison (Drop vs. Flag)
    add_card(slide, 0.55, 1.45, 5.25, 2.62, "Why 'Flag, Never Drop' Beats Drop-at-Ingest", accent=TEAL, fill=BG_LIGHT)
    comp_headers = ["Aspect", "Drop at Ingest", "Our 2-Stage QC"]
    comp_rows = [
        ["Audit Trail", "Deleted rows vanish", "100% preserved + qc_detail"],
        ["Market Spikes", "Risk deleting real crises", "Kept (step/persist allowed)"],
        ["Sensor Noise", "All-or-nothing drop", "−3..0 cm → 0; <−3 cm excl."],
        ["Re-tuning Rules", "Requires re-ingestion", "Gold SQL rebuild (~40 s)"],
    ]
    add_styled_table(
        slide,
        0.70,
        1.95,
        4.95,
        1.95,
        comp_headers,
        comp_rows,
        [1.30, 1.65, 2.00],
        font_size=8.8,
        header_size=8.8,
        highlight_cells={(r, 2): (TEAL_BG, NAVY, True) for r in range(4)},
    )

    # Bottom-left: 4 QC checks + operational catch
    add_card(slide, 0.55, 4.22, 5.25, 2.70, "4 Automated Silver Checks + 8 Gold Assertions", accent=ORANGE, fill=WHITE)
    add_bullets(
        slide,
        0.72,
        4.70,
        4.92,
        2.15,
        [
            ("Silver Flags:", "qc_flag_missing, range, step, persistence, any (+ column-level qc_detail on wide tables)."),
            ("Gold Domain Rules:", "Prices/load/gen drop only range flags (flat Swiss gas gen & price spikes are real!)."),
            ("8 Automated Gold Checks:", "Zero duplicate keys, 168 h/week for CH prices, no null keys — build fails loudly on breach."),
            ("Operational Win:", "SFOE silently moved its CSV URL in autumn 2026 → our >21-day stale-data warning caught it immediately."),
        ],
        size=9.5,
        space_after=5.5,
    )

    # Right: Live Lake QC Table from v_pipeline_status
    add_textbox(slide, 6.05, 1.45, 6.73, 0.30, "Live Silver Lake Integrity (from v_pipeline_status, Nov 2026)", size=11.5, color=NAVY, bold=True)
    qc_headers = ["Silver Table", "Rows", "Flagged", "Rate", "Primary Cause / Handling"]
    qc_rows = [
        ["meteoswiss_daily", "3,530,662", "108,920", "3.08%", "Neg. snow (−97 cm err vs −3..0 cm noise)"],
        ["slf_snow_daily", "2,239,492", "33,063", "1.48%", "Alpine sensor steps & winter drift"],
        ["entsoe_prices", "815,266", "65", "0.01%", "Extreme spikes kept; range-only filter"],
        ["entsoe_generation", "612,045", "6,879", "1.12%", "Flat Swiss gas gen (real → kept in Gold)"],
        ["entsoe_load", "104,318", "51", "0.05%", "Rare step jumps; range-only filter"],
        ["worldbank_comm.", "50,977", "459", "0.90%", "Historical missing commodity series"],
        ["sfoe_reservoirs", "7,020", "6", "0.09%", "Minor weekly reporting anomalies"],
    ]
    hi_qc = {
        (0, 3): (ORANGE_BG, ORANGE, True),
        (3, 3): (BLUE_BG, BLUE, True),
        (2, 3): (TEAL_BG, TEAL, True),
    }
    add_styled_table(
        slide,
        6.05,
        1.82,
        6.73,
        3.65,
        qc_headers,
        qc_rows,
        [1.55, 0.95, 0.80, 0.68, 2.75],
        font_size=8.8,
        header_size=8.8,
        alignments=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.LEFT],
        highlight_cells=hi_qc,
    )

    # Bottom-right highlight card: Real example
    add_rect(slide, 6.05, 5.62, 6.73, 1.30, fill_color=ORANGE_BG, border_color=ORANGE, border_pt=1.0, rounded=True)
    add_textbox(slide, 6.22, 5.72, 6.40, 0.25, "REAL-WORLD CATCH: WHY DOMAIN CONTEXT MATTERS", size=9.0, color=ORANGE, bold=True)
    add_textbox(
        slide,
        6.22,
        6.00,
        6.40,
        0.84,
        "1) MeteoSwiss snow sensors report −1 to −3 cm (calibration noise → mapped to 0 cm) AND −97 cm (hardware faults → excluded).\n"
        "2) Swiss gas generation stays flat for days → triggers persistence flag, yet is 100% real market behavior → kept in Gold.",
        size=9.5,
        color=INK,
        line_spacing=1.2,
    )

    add_notes(
        slide,
        "Speaker: Stefan (Slides 7–8, 14).\n"
        "For RQ4, our core methodological rule is 'Silver flags, Gold decides — never drop raw rows'. "
        "Why? Because blindly dropping flagged rows either destroys real market behavior—like flat Swiss gas generation or "
        "2022 price spikes—or hides sensor quirks like negative snow depths. By attaching boolean flags and column-level "
        "qc_detail in Silver, Gold can apply tailored inclusion rules and run 8 automated post-build assertions. "
        "Even better: our ingestion stale-data warning caught SFOE silently moving its CSV URL in autumn 2026.",
    )


def build_slide_08_gold_modeling(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        8,
        "Gold Layer & Aggregation",
        "Weekly Star Schema & Why Naive Aggregations Fail",
        "Aligning 15-min electricity markets, 607 daily weather stations, weekly reservoirs, and monthly gas onto one ISO-week grain.",
        GOLD_BG,
        GOLD,
    )

    # Left: Custom Star Schema Diagram
    add_card(slide, 0.55, 1.45, 5.45, 5.47, "Gold Weekly Star Schema (Athena Parquet)", accent=GOLD, fill=BG_LIGHT)

    # Center Dim table
    add_rect(slide, 2.00, 2.02, 2.55, 1.28, fill_color=NAVY, rounded=True)
    add_textbox(slide, 2.10, 2.08, 2.35, 0.26, "gold_dim_week (DIM)", size=10.0, color=GOLD, bold=True, align=PP_ALIGN.CENTER)
    add_textbox(
        slide, 2.10, 2.36, 2.35, 0.88,
        "PK: week_start (ISO Mon, UTC)\niso_year, iso_week, month_start\nis_winter (Oct–Mar), hydro_year\nis_complete (1,874 weeks)",
        size=8.6, color=WHITE, align=PP_ALIGN.CENTER, line_spacing=1.15,
    )

    # Connectors (simple lines/arrows)
    add_rect(slide, 3.26, 3.30, 0.03, 0.32, fill_color=MUTED)
    add_rect(slide, 1.85, 3.60, 2.85, 0.03, fill_color=MUTED)
    add_rect(slide, 1.85, 3.60, 0.03, 0.25, fill_color=MUTED)
    add_rect(slide, 4.67, 3.60, 0.03, 0.25, fill_color=MUTED)

    # Left Fact: gold_market_weekly
    add_rect(slide, 0.72, 3.85, 2.45, 1.72, fill_color=WHITE, border_color=ORANGE, border_pt=1.2, rounded=True)
    add_textbox(slide, 0.82, 3.92, 2.25, 0.25, "gold_market_weekly", size=9.5, color=ORANGE, bold=True)
    add_textbox(
        slide, 0.82, 4.18, 2.25, 1.32,
        "FK: week_start (622 wks)\n• Prices CH/DE/FR/IT_NORD\n• Swiss premium vs. neighbours\n• CH load & gen (MWh)\n• EU Gas TTF (USD/mmbtu)",
        size=8.5, color=INK, line_spacing=1.18,
    )

    # Right Fact: gold_hydro_weekly
    add_rect(slide, 3.38, 3.85, 2.45, 1.72, fill_color=WHITE, border_color=BLUE, border_pt=1.2, rounded=True)
    add_textbox(slide, 3.48, 3.92, 2.25, 0.25, "gold_hydro_weekly", size=9.5, color=BLUE, bold=True)
    add_textbox(
        slide, 3.48, 4.18, 2.25, 1.32,
        "FK: week_start × region\n(9,370 rows, 5 regions)\n• Temp, precip, snow depth\n• *_anom vs. 1991–2020\n• Reservoir fill & anom_pp",
        size=8.5, color=INK, line_spacing=1.18,
    )

    # Bottom Views & Results bar
    add_rect(slide, 0.72, 5.75, 5.11, 1.00, fill_color=BLUE_BG, border_color=BLUE, border_pt=0.75, rounded=True)
    add_textbox(slide, 0.85, 5.82, 4.85, 0.22, "Athena Views & Published Model Tables", size=9.2, color=BLUE, bold=True)
    add_textbox(
        slide, 0.85, 6.06, 4.85, 0.64,
        "Views: v_weekly_wide (RQ1)  •  v_rq2_reservoir (RQ2)  •  v_pipeline_status\n"
        "Model Results: gold_rq1_effects  •  gold_rq2_predictions  •  gold_rq2_scores",
        size=8.6, color=INK, line_spacing=1.2,
    )

    # Right: 4 Methodological Justifications (Naive vs. Our Method)
    add_textbox(slide, 6.25, 1.45, 6.53, 0.30, "4 Methodological Traps Solved in Gold SQL", size=11.8, color=NAVY, bold=True)
    rules = [
        (
            "1. Duration-Weighted Averages — not Row Counts",
            "CH switched from 60-min to 15-min intervals on 2026-11-04 (DE/FR on 2025-10-01). Naive AVG() would overweight 15-min periods 4×; we compute Σ(val·Δt)/ΣΔt.",
            ORANGE,
        ),
        (
            "2. Station-First Anomalies — not Regional Raw Means",
            "High-altitude IMIS stations joined in the late 1990s. Averaging raw snow depth across a changing station mix creates fake trends; we compute per-station 1991–2020 anomalies first (≥10 ref yrs, ≥5 days/wk).",
            BLUE,
        ),
        (
            "3. Strict UTC + ISO Week & Stock Alignment",
            "UTC eliminates CET/CEST DST duplicates & missing hours. SFOE's Monday date is Sunday 24:00 stock → aligned to week_start + 7d as end-of-week stock.",
            TEAL,
        ),
        (
            "4. Market Continuity & Sequence Filtering",
            "Stitches DE_AT_LU (pre-Oct 2018) + DE_LU into one continuous 'DE' series and filters to sequence = 1 (excluding unidentified DE 15-min sequence 2).",
            GOLD,
        ),
    ]
    for i, (head, desc, acc) in enumerate(rules):
        y = 1.85 + i * 1.28
        add_card(slide, 6.25, y, 6.53, 1.15, "", accent=acc, fill=WHITE)
        add_textbox(slide, 6.42, y + 0.14, 6.20, 0.28, head, size=10.5, color=NAVY, bold=True)
        add_textbox(slide, 6.42, y + 0.44, 6.20, 0.65, desc, size=9.2, color=MUTED, line_spacing=1.15)

    add_notes(
        slide,
        "Speaker: Stefan.\n"
        "Gold materializes a clean weekly Star Schema centered on gold_dim_week. Notice four methodological traps we explicitly "
        "solved in SQL: First, duration-weighted averaging handles the 2025–2026 European switch to 15-minute day-ahead intervals. "
        "Second, computing anomalies per station against the 1991–2020 WMO normal before averaging regionally eliminates station-mix "
        "bias. Third, strict UTC and Sunday-24:00 stock alignment prevent subtle off-by-one leakage. Fourth, stitching DE_AT_LU and "
        "DE_LU keeps our German benchmark continuous back to 2015.",
    )


def build_slide_09_model_justification(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        9,
        "Methodology Justification  •  Modeling",
        "Statistical Design: Why Interpretable OLS Over Black-Box ML?",
        "Matching model complexity to sample size (n = 620 weeks), autocorrelation structure, and explanatory vs. forecasting goals.",
        ORANGE_BG,
        ORANGE,
    )

    # Left Card: RQ1 Econometric Justification
    add_card(slide, 0.55, 1.45, 5.95, 4.72, "RQ1: Explanatory Model (Winter Premium)", accent=ORANGE, fill=WHITE, title_size=12.5)
    rq1_headers = ["Decision", "Chosen vs. Alternative", "Justification"]
    rq1_rows = [
        ["Model Class", "OLS + Winter Interactions\nvs. XGBoost / RF", "Goal is causal-style marginal effects (€/MWh per 1 SD) with exact CIs & p-values, not black-box prediction."],
        ["Standard Errors", "Newey-West HAC (4 & 13 lags)\nvs. Standard OLS SE", "Weekly prices & reservoirs are strongly autocorrelated; classic SEs severely understate uncertainty."],
        ["Spatial Spec.", "Separate National & Regional\nvs. Mixed Model", "Regional hydro anomalies are highly collinear; mixing them inflates variance & flips signs."],
        ["Crisis Control", "2022 Dummy + Subsamples\nvs. Full-Sample Only", "Tests whether 2021–2023 energy crisis drives results (excl. 2022, excl. 2021–23, 2020+, per neighbour)."],
    ]
    add_styled_table(
        slide, 0.72, 1.98, 5.61, 4.02, rq1_headers, rq1_rows, [1.15, 1.78, 2.68],
        font_size=8.8, header_size=9.0,
        highlight_cells={(r, 1): (ORANGE_BG, NAVY, True) for r in range(4)},
    )

    # Right Card: RQ2 Forecasting Justification
    add_card(slide, 6.83, 1.45, 5.95, 4.72, "RQ2: Forecasting Model (Reservoir Fill)", accent=BLUE, fill=WHITE, title_size=12.5)
    rq2_headers = ["Decision", "Chosen vs. Alternative", "Justification"]
    rq2_rows = [
        ["Target Variable", "Fill Anomaly (pp vs. 2000–20)\nvs. Raw Fill %", "Removes the trivial seasonal sine wave so skill reflects true deviation forecasting, not seasonality."],
        ["Model Class", "Direct Lagged OLS (h=4/13/26)\nvs. LSTM / Deep Learning", "Only ~469 training weeks (9 yrs); parsimonious OLS avoids overfitting & keeps coefficients transparent."],
        ["Seasonality", "Snow × sin/cos(iso_week)\nvs. Linear Snow Term", "Snowpack physically drives spring/summer melt inflows, not autumn storage — interaction captures physics."],
        ["Validation", "Temporal Split (15–23 / 24–26)\nvs. Random K-Fold CV", "Random CV leaks future autocorrelated weeks; strict chronological split + 2000–23 robustness check."],
    ]
    add_styled_table(
        slide, 7.00, 1.98, 5.61, 4.02, rq2_headers, rq2_rows, [1.15, 1.78, 2.68],
        font_size=8.8, header_size=9.0,
        highlight_cells={(r, 1): (BLUE_BG, NAVY, True) for r in range(4)},
    )

    # Bottom takeaway strip
    add_rect(slide, 0.55, 6.30, 12.23, 0.62, fill_color=NAVY, rounded=True)
    add_textbox(
        slide, 0.78, 6.40, 11.8, 0.42,
        "4-Model Benchmark Ladder in RQ2:  Climatology (normal year)  →  Persistence  →  Reservoir-Only (AR-like)  →  Reservoir + Weather  isolates the exact marginal value of weather data.",
        size=10.5, color=WHITE, bold=True,
    )

    add_notes(
        slide,
        "Speaker: Max (Slides 9–13, 15).\n"
        "Before showing numbers, let's justify our statistical methodology. Why OLS instead of XGBoost or LSTMs? "
        "In RQ1, our goal is inference—comparing EUR/MWh per standard deviation across hydrology and gas with valid confidence "
        "intervals under autocorrelation, which requires Newey-West HAC standard errors. "
        "In RQ2, with 469 training weeks, deep learning overfits quickly; predicting anomalies via direct lagged OLS with "
        "sin/cos snow interactions respects both physical snowmelt timing and strict chronological train/test separation.",
    )


def build_slide_10_rq1_results(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        10,
        "RQ1 Results  •  Winter Premium Drivers",
        "Hydrology & Gas Jointly Explain 43% of Weekly Premium Variation",
        "Base national OLS (n = 620 weeks, 2015–2026, Newey-West 4 lags): fuller reservoirs & deeper snow lower the winter premium; gas raises it.",
        ORANGE_BG,
        ORANGE,
    )

    # Top 4 KPI Cards
    add_kpi_card(slide, 0.55, 1.40, 2.92, 1.05, "−3.28 €/MWh", "Reservoir Fill (+1 SD)", "p < 0.0001  (−0.455 €/pp)", accent=BLUE)
    add_kpi_card(slide, 3.65, 1.40, 2.92, 1.05, "−2.10 €/MWh", "Snow Depth (+1 SD)", "p = 0.0002  (−0.096 €/cm)", accent=TEAL)
    add_kpi_card(slide, 6.75, 1.40, 2.92, 1.05, "+5.87 €/MWh", "EU Gas TTF (+1 SD)", "p < 0.0001  (+0.528 €/$)", accent=ORANGE)
    add_kpi_card(slide, 9.85, 1.40, 2.93, 1.05, "8.5% vs. 5.9%", "Incremental R² Block", "Hydrology block > Gas block (Total R² 43%)", accent=NAVY)

    # Two side-by-side charts
    add_image_fit(slide, CHARTS / "rq1_effects.png", 0.55, 2.60, 6.75, 3.65, border=True)
    add_image_fit(slide, CHARTS / "rq1_fill_vs_premium.png", 7.45, 2.60, 5.33, 3.65, border=True)

    # Bottom synthesis strip
    add_rect(slide, 0.55, 6.38, 12.23, 0.56, fill_color=BG_LIGHT, border_color=BORDER, rounded=True)
    add_textbox(
        slide, 0.72, 6.47, 11.9, 0.38,
        "Key Finding:  In summer, gas has zero significant effect on the Swiss spread — in winter, BOTH Alpine hydro scarcity (reservoirs + snowpack) and European gas jointly drive the premium.",
        size=10.3, color=NAVY, bold=True,
    )

    add_notes(
        slide,
        "Speaker: Max.\n"
        "Here are our main RQ1 results across 620 complete weeks from 2015 to November 2026. "
        "In winter, reservoirs 1 standard deviation fuller lower the Swiss premium by 3.28 EUR/MWh, deeper snow lowers it by "
        "2.10 EUR/MWh, and 1 SD higher European gas raises it by 5.87 EUR/MWh—all highly significant. "
        "Crucially, the hydrology block contributes 8.5% incremental R-squared versus 5.9% for gas. "
        "On the right, you can see that emptier reservoirs push up the winter premium in BOTH low-gas and high-gas regimes.",
    )


def build_slide_11_rq1_robustness(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        11,
        "RQ1 Robustness & Comparisons",
        "Hydrology Holds Across Every Spec; Gas Flips Sign Against Italy",
        "8 specification checks confirm hydro effects are structural, while gas reflects each neighbour's generation mix.",
        ORANGE_BG,
        ORANGE,
    )

    # Top chart: robustness forest plot
    add_image_fit(slide, CHARTS / "rq1_robustness.png", 0.55, 1.38, 12.23, 3.45, border=True)

    # Bottom-left: Compact robustness table
    headers = ["Specification", "n", "R²", "Fill (1 SD)", "Snow (1 SD)", "Gas (1 SD)"]
    rows = [
        ["Base (2015–2026, NW4)", "620", "0.43", "−3.28***", "−2.10***", "+5.87***"],
        ["Post-2020 (2020+)", "359", "0.45", "−5.77***", "−3.84***", "+3.94*"],
        ["Excl. 2022 / Excl. 21–23", "568 / 464", "0.48 / 0.51", "−2.84 / −2.06***", "−1.94 / −1.60***", "+4.28 / +5.44***"],
        ["vs. Germany (DE)", "620", "0.50", "−3.59***", "−1.81*", "+10.97***"],
        ["vs. France (FR)", "620", "0.25", "−2.95*", "−3.61*", "+12.40**"],
        ["vs. Northern Italy (IT_NORD)", "620", "0.44", "−3.30**", "−0.87 (n.s.)", "−5.76***"],
    ]
    hi_rob = {
        (5, 5): (RED_BG, RED_SOFT, True),
        (3, 5): (ORANGE_BG, ORANGE, True),
        (4, 5): (ORANGE_BG, ORANGE, True),
        (1, 3): (BLUE_BG, BLUE, True),
    }
    add_styled_table(
        slide, 0.55, 4.95, 7.65, 2.00, headers, rows, [2.25, 0.85, 0.85, 1.25, 1.25, 1.20],
        font_size=8.6, header_size=8.6,
        alignments=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT],
        highlight_cells=hi_rob,
    )

    # Bottom-right: Economic interpretation card
    add_card(slide, 8.38, 4.95, 4.40, 2.00, "Economic Interpretation of Comparisons", accent=NAVY, fill=BG_LIGHT, title_size=10.5)
    add_bullets(
        slide, 8.52, 5.40, 4.12, 1.48,
        [
            ("Not Just 2022:", "Excluding 2021–2023 even raises R² to 0.51 — hydro effects remain highly significant."),
            ("Why Gas Flips vs. Italy:", "DE (wind/coal) & FR (nuclear) stay cheaper when gas surges (+11–12 €/MWh), whereas Italy is gas-marginal → CH becomes cheaper than IT (−5.76 €/MWh)."),
        ],
        size=9.1,
        space_after=5.0,
    )

    add_notes(
        slide,
        "Speaker: Max.\n"
        "A legitimate criticism of any 2015–2026 European power study is: 'Isn't this just the 2022 energy crisis?' "
        "Our robustness checks answer that directly. Excluding 2022—or even all of 2021 to 2023—leaves both reservoir fill and "
        "snow depth highly significant with the exact same negative sign, and R-squared actually rises to 0.51. "
        "Even more telling is the cross-neighbour comparison: gas raises Switzerland's premium against Germany (+11 EUR) and "
        "France (+12.4 EUR), but LOWERS it against Northern Italy (−5.8 EUR), because Italy itself relies heavily on gas-fired generation.",
    )


def build_slide_12_rq2_results(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        12,
        "RQ2 Results  •  Reservoir Forecast",
        "Early Snow & Weather Cut 13-Week Forecast Error by One Third",
        "Strict out-of-sample test (2024–2026, n = 151 weeks, trained on 2015–2023): weather skill grows with forecast horizon.",
        BLUE_BG,
        BLUE,
    )

    # Left: Forecast vs Actual chart
    add_image_fit(slide, CHARTS / "rq2_forecast_vs_actual.png", 0.55, 1.45, 8.05, 5.42, border=True)

    # Right: Horizon KPI stack + takeaway
    add_kpi_card(
        slide, 8.82, 1.45, 3.96, 1.25, "2.8 pp MAE", "4-Week Horizon (TotalCH)",
        "+59% vs. climatology (6.9 pp)  |  +10% vs. reservoir-only", accent=TEAL
    )
    add_kpi_card(
        slide, 8.82, 2.82, 3.96, 1.25, "4.6 pp MAE", "13-Week Horizon (TotalCH)",
        "+33% vs. climatology (6.9 pp)  |  +8% vs. reservoir-only", accent=BLUE
    )
    add_kpi_card(
        slide, 8.82, 4.19, 3.96, 1.25, "4.8 pp MAE", "26-Week Horizon (TotalCH)",
        "+31% vs. climatology (6.9 pp)  |  +19% vs. reservoir-only", accent=ORANGE
    )

    add_rect(slide, 8.82, 5.58, 3.96, 1.29, fill_color=NAVY, rounded=True)
    add_textbox(slide, 8.98, 5.68, 3.65, 0.24, "WHY WEATHER SKILL GROWS AT 26 WEEKS", size=8.6, color=ORANGE, bold=True)
    add_textbox(
        slide, 8.98, 5.95, 3.65, 0.85,
        "At 4 weeks, today's fill level dominates (inertia). By 26 weeks, initial state decays and winter snowpack (snow × season) becomes the key leading indicator of summer refill.",
        size=9.2, color=WHITE, line_spacing=1.18,
    )

    add_notes(
        slide,
        "Speaker: Max.\n"
        "Turning to RQ2: can we forecast Swiss reservoir levels 4, 13, and 26 weeks ahead using early snow and weather anomalies? "
        "On the completely held-out 2024–2026 test period, our 13-week national model achieves 4.6 percentage points MAE versus "
        "6.9 pp for a normal-year climatology baseline—a 33% error reduction. Notice how the orange 'Reservoir + weather' line "
        "tracks the dry 2026 refill much better than climatology. And crucially, the marginal gain from adding weather over "
        "reservoir-only jumps to +19% at the 26-week horizon.",
    )


def build_slide_13_rq2_comparison(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        13,
        "RQ2 Comparisons  •  Models & Regions",
        "Model Ladder, Regional Nuance & Training-Window Robustness",
        "Comparing all 4 models across 5 SFOE regions and testing sensitivity to a 24-year (2000–2023) training window.",
        BLUE_BG,
        BLUE,
    )

    # Top: Error by horizon & region chart
    add_image_fit(slide, CHARTS / "rq2_error_by_horizon.png", 0.55, 1.38, 12.23, 3.20, border=True)

    # Bottom-left: Regional comparison table (h=13 & h=26)
    add_textbox(slide, 0.55, 4.68, 6.85, 0.26, "Out-of-Sample Skill of 'Reservoir + Weather' (Test 2024–2026)", size=10.5, color=NAVY, bold=True)
    reg_headers = ["Region", "13w MAE", "13w vs. Res.", "26w MAE", "26w vs. Res.", "26w vs. Clim."]
    reg_rows = [
        ["TotalCH", "4.6 pp", "+8%", "4.8 pp", "+19%", "+31%"],
        ["Wallis", "4.0 pp", "+9%", "4.1 pp", "+17%", "+23%"],
        ["UebrigCH", "5.9 pp", "+6%", "5.6 pp", "+24%", "+23%"],
        ["Graubuenden", "7.0 pp", "−2%", "7.6 pp", "+7%", "+18%"],
        ["Tessin", "7.8 pp", "+5%", "10.2 pp", "−7%", "−1%"],
    ]
    hi_reg = {
        (0, 4): (TEAL_BG, TEAL, True),
        (1, 4): (TEAL_BG, TEAL, True),
        (2, 4): (TEAL_BG, TEAL, True),
        (4, 4): (RED_BG, RED_SOFT, True),
    }
    add_styled_table(
        slide, 0.55, 4.98, 6.85, 1.96, reg_headers, reg_rows, [1.45, 0.95, 1.15, 0.95, 1.15, 1.20],
        font_size=8.8, header_size=8.7,
        alignments=[PP_ALIGN.LEFT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT, PP_ALIGN.RIGHT],
        highlight_cells=hi_reg,
    )

    # Bottom-right: Regional & Training-Window Justification card
    add_card(slide, 7.60, 4.68, 5.18, 2.26, "Why Regions & Windows Differ", accent=ORANGE, fill=BG_LIGHT, title_size=10.8)
    add_bullets(
        slide, 7.76, 5.15, 4.86, 1.72,
        [
            ("High-Storage Alpine Core:", "Wallis (+17%) & UebrigCH (+24% at 26w) show strong snow-melt predictability."),
            ("Why Tessin Struggles at 26w:", "Southern-Alps precipitation is flashier with lower multi-month storage buffering (−7% vs. res-only)."),
            ("Train 2015–23 vs. 2000–23:", "24-year window (n ≈ 1,230) confirms positive national weather skill (+9% / +4% / +13%), while 2015–23 better reflects recent climate & dispatch regimes."),
        ],
        size=9.1,
        space_after=5.0,
    )

    add_notes(
        slide,
        "Speaker: Max.\n"
        "Comparing all four models across all five SFOE regions shows why regional disaggregation matters. "
        "In Wallis and UebrigCH, adding weather improves 26-week forecasts by 17% to 24% over reservoir-only. "
        "By contrast, Tessin's southern Alpine climate is driven by fast rain events rather than slow snowmelt, so 26-week "
        "weather skill turns negative. We also tested a longer 2000–2023 training window (over 1,200 weeks): national weather "
        "skill stays positive across all horizons, confirming the signal isn't an artifact of the shorter 2015–2023 window.",
    )


def build_slide_14_dashboard(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        14,
        "BI & Live Demo",
        "Power BI Dashboard Connected Directly to Amazon Athena",
        "Self-service analytics on Gold tables & published model outputs — zero static credentials, offline CSV fallback ready.",
        BLUE_BG,
        BLUE,
    )

    # Top connection architecture bar
    steps = [
        ("S3 Gold Parquet\n+ Glue Catalog", GOLD, GOLD_BG),
        ("Amazon Athena\nViews + gold_rq*", BLUE, BLUE_BG),
        ("Athena ODBC\nAWS SSO (No Keys)", NAVY, BG_ALT),
        ("Power BI Desktop\nImport Mode (5 Pages)", ORANGE, ORANGE_BG),
    ]
    for i, (txt, acc, bg) in enumerate(steps):
        x = 0.55 + i * 3.16
        add_rect(slide, x, 1.48, 2.75, 0.92, fill_color=bg, border_color=acc, border_pt=1.2, rounded=True)
        add_textbox(slide, x + 0.1, 1.58, 2.55, 0.72, txt, size=10.5, color=NAVY, bold=True, align=PP_ALIGN.CENTER, valign=MSO_ANCHOR.MIDDLE)
        if i < 3:
            add_textbox(slide, x + 2.78, 1.72, 0.36, 0.42, "→", size=18, color=MUTED, bold=True, align=PP_ALIGN.CENTER)

    # 5 Dashboard Pages grid (3 on top, 2 on bottom + Live Demo card)
    pages = [
        ("Page 1: Swiss Winter Premium", "Weekly CH vs. DE / FR / IT_NORD spreads, seasonal profiles, and 2015–2026 regime comparison.", "Source: v_weekly_wide", ORANGE),
        ("Page 2: Regional Hydrology", "Interactive slicer across Wallis, Graubünden, Tessin & UebrigCH snow, rain & reservoir anomalies.", "Source: gold_hydro_weekly", BLUE),
        ("Page 3: RQ1 Drivers & Robustness", "Effect sizes per 1 SD with 95% CIs across summer/winter & all 8 robustness specifications.", "Source: gold_rq1_effects", TEAL),
        ("Page 4: RQ2 Reservoir Forecast", "Interactive horizon (4/13/26w) & region selector comparing Actual vs. all 4 forecast models.", "Source: gold_rq2_predictions / scores", BLUE),
        ("Page 5: Data Lake Health (RQ4)", "Live monitoring of Silver/Gold row counts, freshness timestamps, and automated QC flag rates.", "Source: v_pipeline_status", GOLD),
    ]
    for i, (title, desc, src, acc) in enumerate(pages):
        row = i // 3
        col = i % 3
        x = 0.55 + col * 4.15
        y = 2.68 + row * 2.18
        add_card(slide, x, y, 3.93, 1.98, title, accent=acc, fill=WHITE, title_size=11.0)
        add_textbox(slide, x + 0.16, y + 0.52, 3.62, 0.95, desc, size=9.6, color=INK, line_spacing=1.18)
        add_pill(slide, x + 0.16, y + 1.56, 2.55, 0.26, src, BG_ALT, MUTED, size=8.0)

    # 6th slot: Live Demo Switch card
    add_rect(slide, 0.55 + 2 * 4.15, 2.68 + 2.18, 3.93, 1.98, fill_color=NAVY, rounded=True)
    add_rect(slide, 0.55 + 2 * 4.15 + 0.02, 2.68 + 2.18 + 0.02, 3.89, 0.07, fill_color=ORANGE)
    add_textbox(slide, 0.55 + 2 * 4.15 + 0.2, 5.05, 3.55, 0.35, "LIVE DEMO SWITCH", size=13.0, color=ORANGE, bold=True)
    add_textbox(
        slide, 0.55 + 2 * 4.15 + 0.2, 5.45, 3.55, 1.15,
        "Switching to Power BI Desktop (Swissenergy_Visualization.pbip)\n\n"
        "• Direct Athena Import Mode via SSO\n"
        "• Offline CSV fallback via scripts/export_gold.py",
        size=9.6, color=WHITE, line_spacing=1.22,
    )

    add_notes(
        slide,
        "Speaker: Stefan.\n"
        "Our Gold layer and published model tables connect directly to Power BI Desktop via the Amazon Athena ODBC driver "
        "using AWS SSO—no static access keys. We chose Import mode over DirectQuery so interactive slicing across 5 pages is "
        "instant and costs zero Athena scans during presentation. We also have a scripted CSV fallback (export_gold.py). "
        "Let's switch over to Power BI for a quick live demo.",
    )


def build_slide_15_limitations_conclusion(prs: Presentation):
    slide = prs.slides.add_slide(prs.slide_layouts[6])
    add_header_footer(
        slide,
        15,
        "Reflection & Outlook",
        "Limitations, Operational Lessons & Key Takeaways",
        "Transparent assessment of econometric bounds, real-world pipeline resilience, and concrete next steps.",
        NAVY,
        WHITE,
    )

    # 3 balanced columns
    # Col 1: Methodological Limitations
    add_card(slide, 0.55, 1.45, 3.93, 4.58, "Methodological Limitations", accent=ORANGE, fill=WHITE, title_size=12.0)
    add_bullets(
        slide, 0.72, 1.98, 3.60, 3.90,
        [
            ("Correlation ≠ Causation:", "Hydrology, gas, and spreads share common shocks (e.g. French nuclear outages, EU market stress)."),
            ("Economic Dispatch Omitted:", "Operators release or hold water based on forward prices & the 2022 federal winter reserve, not weather alone."),
            ("Canton Approximation:", "sfoe_region maps stations via canton borders, approximating true hydrological catchments."),
            ("Short Forecast Test Window:", "RQ2 out-of-sample test spans ~2.9 years (3 melt seasons, 2024–2026) with overlapping horizons."),
        ],
        size=9.8,
        space_after=8.0,
    )

    # Col 2: Engineering Lessons Learned
    add_card(slide, 4.70, 1.45, 3.93, 4.58, "Engineering Lessons Learned", accent=BLUE, fill=WHITE, title_size=12.0)
    add_bullets(
        slide, 4.87, 1.98, 3.60, 3.90,
        [
            ("External Sources Drift:", "World Bank rotates XLSX URLs monthly; SFOE moved hosts in autumn 2026. Link discovery & stale-data alerts are mandatory."),
            ("Energy Data Is Quirky:", "15-min switches, compressed A03 XML curves, and unidentified DE sequence 2 validated our append-only Bronze design."),
            ("QC Needs Domain Context:", "Flagging without dropping prevented losing real market spikes while cleanly isolating −97 cm snow sensor faults."),
            ("Right-Sized Serverless:", "Lambda + Athena CTAS delivered production automation at ~$1/month with zero ops burden."),
        ],
        size=9.8,
        space_after=8.0,
    )

    # Col 3: Conclusion & Future Work
    add_card(slide, 8.85, 1.45, 3.93, 4.58, "Conclusion & Next Steps", accent=TEAL, fill=BG_LIGHT, title_size=12.0)
    add_bullets(
        slide, 9.02, 1.98, 3.60, 3.90,
        [
            ("All 4 RQs Answered:", "Hydrology is a robust, structural driver of the Swiss winter premium (−3.3 € fill, −2.1 € snow per SD) alongside gas (+5.9 €)."),
            ("Actionable Foresight:", "Early snow & weather cut 13–26w reservoir forecast errors by 31–33% vs. normal year."),
            ("Next (Engineering):", "Automate deploys via GitHub Actions OIDC; identify ENTSO-E DE_LU sequence 2."),
            ("Next (Modeling):", "Add French nuclear availability, forward-price dispatch controls & true catchment polygons."),
        ],
        size=9.8,
        space_after=8.0,
    )

    # Bottom Thank You / Q&A Banner (with subtle pre-Christmas winter touch)
    add_rect(slide, 0.55, 6.20, 12.23, 0.72, fill_color=WINTER_NAVY, rounded=True)
    add_snowflake(slide, 0.92, 6.56, 0.42, (125, 196, 248, 95), rotation_deg=15)
    add_snowflake(slide, 8.20, 6.46, 0.28, (255, 255, 255, 45), rotation_deg=0)
    add_snowflake(slide, 12.42, 6.56, 0.42, (125, 196, 248, 95), rotation_deg=30)
    add_textbox(
        slide, 1.25, 6.32, 7.2, 0.45,
        "Thank you & Happy Holidays!   Questions & Discussion",
        size=14.8, color=WHITE, bold=True,
    )
    add_textbox(
        slide, 8.35, 6.38, 3.75, 0.35,
        "github.com/vonFlarx/Energy_Data_Pipeline",
        size=10.5, color=ICE_BLUE, bold=True, align=PP_ALIGN.RIGHT,
    )

    add_notes(
        slide,
        "Speaker: Max.\n"
        "To wrap up honestly: our econometric models show strong, robust associations—not strict causal proofs—because "
        "reservoir operators also react to forward prices and federal reserve mandates, and canton borders only approximate "
        "river catchments. On the engineering side, real-world APIs broke twice during the semester, and our append-only Bronze "
        "plus automated stale-data alerts proved their worth. Overall, we built a ~$1/month automated AWS lake that answers "
        "all four research questions transparently. Thank you—we're happy to take your questions!",
    )


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    prs = Presentation()
    prs.slide_width = Inches(SLIDE_W)
    prs.slide_height = Inches(SLIDE_H)

    builders = [
        build_slide_01_title,
        build_slide_02_overview_rqs,
        build_slide_03_phenomenon,
        build_slide_04_sources,
        build_slide_05_architecture,
        build_slide_06_arch_justification,
        build_slide_07_data_quality,
        build_slide_08_gold_modeling,
        build_slide_09_model_justification,
        build_slide_10_rq1_results,
        build_slide_11_rq1_robustness,
        build_slide_12_rq2_results,
        build_slide_13_rq2_comparison,
        build_slide_14_dashboard,
        build_slide_15_limitations_conclusion,
    ]
    assert len(builders) == TOTAL_SLIDES, f"Expected {TOTAL_SLIDES} slides, got {len(builders)}"
    for fn in builders:
        fn(prs)

    OUT_PPTX.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(OUT_PPTX))
    print(f"Saved {TOTAL_SLIDES}-slide presentation to: {OUT_PPTX}")


if __name__ == "__main__":
    main()
