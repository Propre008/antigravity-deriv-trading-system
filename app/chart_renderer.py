"""TradingView-inspired dark-mode PNG chart renderer for Telegram & Cloud UI."""

from __future__ import annotations

import io
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

IMG_W = 1200
IMG_H = 675
MARGIN_L = 28
MARGIN_R = 122
MARGIN_T = 68
MARGIN_B = 46

BG_COLOR = (10, 15, 24, 255)
HEADER_BG = (15, 22, 34, 255)
GRID_COLOR = (25, 35, 52, 255)
BORDER_COLOR = (38, 52, 74, 255)
TEXT_MAIN = (232, 240, 252, 255)
TEXT_MUTED = (142, 162, 190, 255)

BULL_CANDLE = (8, 153, 129, 255)
BEAR_CANDLE = (242, 54, 69, 255)
LIVE_BORDER = (0, 176, 255, 255)

TENKAN_COLOR = (41, 121, 255, 255)
KIJUN_COLOR = (255, 82, 82, 255)
KUMO_BULL_FILL = (8, 153, 129, 44)
KUMO_BEAR_FILL = (242, 54, 69, 44)
SPAN_A_LINE = (8, 153, 129, 130)
SPAN_B_LINE = (242, 54, 69, 130)

BULL_FVG_FILL = (30, 136, 229, 48)
BULL_FVG_BORDER = (30, 136, 229, 170)
BEAR_FVG_FILL = (171, 71, 188, 50)
BEAR_FVG_BORDER = (171, 71, 188, 180)
BULL_OB_BORDER = (0, 230, 118, 145)
BEAR_OB_BORDER = (255, 112, 67, 145)

TP_BOX_FILL = (0, 230, 118, 42)
SL_BOX_FILL = (242, 54, 69, 46)
TP_LINE = (0, 230, 118, 220)
SL_LINE = (255, 82, 82, 220)
ENTRY_LINE = (190, 205, 225, 200)

_FONT_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/segoeui.ttf",
    "C:/Windows/Fonts/arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
)
_BOLD_CANDIDATES = (
    "C:/Windows/Fonts/segoeuib.ttf",
    "C:/Windows/Fonts/arialbd.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
)


def _load_font(size: int, bold: bool = False) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    candidates = _BOLD_CANDIDATES if bold else _FONT_CANDIDATES
    for path in candidates:
        if Path(path).exists():
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    try:
        return ImageFont.load_default(size=size)
    except TypeError:
        return ImageFont.load_default()


_ASCII_REPLACEMENTS = str.maketrans(
    {
        "é": "e",
        "è": "e",
        "ê": "e",
        "ë": "e",
        "à": "a",
        "â": "a",
        "ä": "a",
        "ù": "u",
        "û": "u",
        "ü": "u",
        "î": "i",
        "ï": "i",
        "ô": "o",
        "ö": "o",
        "ç": "c",
        "É": "E",
        "È": "E",
        "Ê": "E",
        "À": "A",
        "Ç": "C",
        "•": "|",
        "·": "|",
        "—": "-",
        "–": "-",
        "≈": "~",
        "≥": ">=",
        "≤": "<=",
        "→": "->",
        "…": "...",
        "’": "'",
        "‘": "'",
        "“": '"',
        "”": '"',
    }
)


def _ascii_safe(text: str) -> str:
    """Keep PNG text 100% ASCII so Pillow's Linux fallback font never draws tofu boxes."""
    return str(text).translate(_ASCII_REPLACEMENTS).encode("ascii", "ignore").decode("ascii")


def _tick_badge_style(tick_badge: str) -> tuple[str, tuple[int, int, int, int], tuple[int, int, int, int]] | None:
    tb = tick_badge.upper().strip()
    if tb == "2S":
        return "2s STANDARD", (255, 179, 0, 255), (26, 16, 4, 255)
    if tb == "1S":
        return "1s RAPIDE", (124, 77, 255, 255), (245, 248, 255, 255)
    if tb in ("JUMP", "STEP"):
        return tb, (58, 74, 98, 255), (232, 240, 252, 255)
    return None


def _fmt_price(val: float | None, prec: int) -> str:
    if val is None:
        return "N/D"
    return f"{val:.{prec}f}"


def _status_badge_style(status: str) -> tuple[tuple[int, int, int, 255], tuple[int, int, int, 255]]:
    if status.startswith("A+"):
        return (0, 230, 118, 255), (6, 28, 18, 255)
    if status.startswith("B+"):
        return (0, 176, 255, 255), (6, 22, 34, 255)
    if status == "PULLBACK":
        return (255, 179, 0, 255), (30, 20, 4, 255)
    if status == "WATCH":
        return (120, 144, 176, 255), (245, 248, 255, 255)
    return (72, 86, 108, 255), (218, 226, 238, 255)


def _draw_kumo_and_lines(
    overlay: ImageDraw.ImageDraw,
    base_draw: ImageDraw.ImageDraw,
    tenkan: list[float | None],
    kijun: list[float | None],
    span_a: list[float | None],
    span_b: list[float | None],
    col_x: Any,
    price_y: Any,
) -> None:
    # Cloud polygon slices
    for i in range(max(0, min(len(span_a), len(span_b)) - 1)):
        a0, a1 = span_a[i], span_a[i + 1]
        b0, b1 = span_b[i], span_b[i + 1]
        if None in (a0, a1, b0, b1):
            continue
        x0, x1 = col_x(i), col_x(i + 1)
        poly = [(x0, price_y(a0)), (x1, price_y(a1)), (x1, price_y(b1)), (x0, price_y(b0))]
        bullish = (a0 + a1) >= (b0 + b1)
        overlay.polygon(poly, fill=KUMO_BULL_FILL if bullish else KUMO_BEAR_FILL)
        overlay.line([(x0, price_y(a0)), (x1, price_y(a1))], fill=SPAN_A_LINE, width=1)
        overlay.line([(x0, price_y(b0)), (x1, price_y(b1))], fill=SPAN_B_LINE, width=1)

    for series, color in ((kijun, KIJUN_COLOR), (tenkan, TENKAN_COLOR)):
        pts = [(col_x(i), price_y(v)) for i, v in enumerate(series) if v is not None]
        if len(pts) >= 2:
            base_draw.line(pts, fill=color, width=2)


def _draw_zones(
    overlay: ImageDraw.ImageDraw,
    zones: dict[str, list[dict[str, Any]]],
    total_cols: int,
    price_min: float,
    price_max: float,
    col_x: Any,
    price_y: Any,
    font_xs: ImageFont.ImageFont | ImageFont.FreeTypeFont,
) -> None:
    right_edge = col_x(total_cols - 1)
    plot_left = col_x(0)

    def _paint(items: list[dict[str, Any]], fill: tuple[int, int, int, int], border: tuple[int, int, int, int], label: str, max_draw: int) -> None:
        # Keep closest/most recent zones first to avoid cluttering old irrelevant zones
        filtered = [
            z for z in items
            if z["top"] >= price_min and z["bottom"] <= price_max
        ][-max_draw:]
        for z in filtered:
            x0 = max(plot_left, col_x(z["start_col"]))
            y0 = price_y(min(z["top"], price_max))
            y1 = price_y(max(z["bottom"], price_min))
            if y1 - y0 < 3:
                y1 = y0 + 3
            overlay.rectangle([x0, y0, right_edge, y1], fill=fill, outline=border, width=1)
            if y1 - y0 >= 14:
                overlay.text((x0 + 6, y0 + 2), label, fill=border, font=font_xs)

    _paint(zones.get("bull_fvgs", []), BULL_FVG_FILL, BULL_FVG_BORDER, "BULL FVG", 5)
    _paint(zones.get("bear_fvgs", []), BEAR_FVG_FILL, BEAR_FVG_BORDER, "BEAR FVG", 5)
    _paint(zones.get("bull_obs", []), (0, 230, 118, 22), BULL_OB_BORDER, "BULL OB", 3)
    _paint(zones.get("bear_obs", []), (255, 112, 67, 22), BEAR_OB_BORDER, "BEAR OB", 3)


def _draw_price_tag(
    draw: ImageDraw.ImageDraw,
    y: float,
    text: str,
    bg: tuple[int, int, int, int],
    fg: tuple[int, int, int, int],
    font: ImageFont.ImageFont | ImageFont.FreeTypeFont,
    occupied_y: list[float],
) -> None:
    plot_right = IMG_W - MARGIN_R
    y_min = MARGIN_T + 10
    y_max = IMG_H - MARGIN_B - 10
    y_clamped = max(y_min, min(y_max, y))
    for _ in range(12):
        conflict = next((p for p in occupied_y if abs(y_clamped - p) < 19), None)
        if conflict is None:
            break
        candidate_down = conflict + 19
        candidate_up = conflict - 19
        if candidate_down <= y_max and all(abs(candidate_down - p) >= 19 for p in occupied_y):
            y_clamped = candidate_down
            break
        if candidate_up >= y_min and all(abs(candidate_up - p) >= 19 for p in occupied_y):
            y_clamped = candidate_up
            break
        y_clamped = min(y_max, candidate_down) if candidate_down <= y_max else max(y_min, candidate_up)
    occupied_y.append(y_clamped)
    draw.rounded_rectangle([plot_right + 4, y_clamped - 9, IMG_W - 6, y_clamped + 9], radius=4, fill=bg)
    draw.text((plot_right + 9, y_clamped - 7), _ascii_safe(text), fill=fg, font=font)


def render_chart_png(bundle: dict[str, Any]) -> bytes:
    """Render a TradingView-style 1200x675 dark-mode PNG chart from `prepare_chart_bundle`."""
    analysis = bundle.get("analysis", {})
    bars: list[dict[str, float]] = bundle.get("bars", [])
    prec = int(analysis.get("precision", 2) or 2)

    img = Image.new("RGBA", (IMG_W, IMG_H), BG_COLOR)
    overlay = Image.new("RGBA", (IMG_W, IMG_H), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    ov_draw = ImageDraw.Draw(overlay)

    font_title = _load_font(20, bold=True)
    font_sub = _load_font(13, bold=False)
    font_badge = _load_font(13, bold=True)
    font_axis = _load_font(12, bold=True)
    font_xs = _load_font(11, bold=True)

    # Header bar
    draw.rectangle([0, 0, IMG_W, MARGIN_T - 6], fill=HEADER_BG)
    draw.line([(0, MARGIN_T - 6), (IMG_W, MARGIN_T - 6)], fill=BORDER_COLOR, width=1)

    name = _ascii_safe(str(analysis.get("mt5_name") or analysis.get("name") or analysis.get("symbol") or "DERIV"))
    code = _ascii_safe(str(analysis.get("deriv_code", "")))
    tick_badge = _ascii_safe(str(analysis.get("tick_badge", "")))
    if not tick_badge:
        code_u = code.upper()
        if code_u in ("R_10", "R_25", "R_50", "R_75", "R_100"):
            tick_badge = "2s"
        elif code_u.startswith("1HZ") or "(1S)" in name.upper():
            tick_badge = "1s"
        elif code_u.startswith("JD"):
            tick_badge = "JUMP"
        elif code_u == "STEP_INDEX":
            tick_badge = "STEP"

    status = _ascii_safe(str(analysis.get("status", "NO-TRADE")))
    score = analysis.get("score", 0)
    live_p = analysis.get("live_price")
    closed_p = analysis.get("closed_price")
    bar_utc = _ascii_safe(str(analysis.get("closed_bar_utc", "N/D")))

    title_badge = f" [{tick_badge}]" if tick_badge else ""
    draw.text((MARGIN_L, 10), f"{name}{title_badge} ({code}) | 5m", fill=TEXT_MAIN, font=font_title)
    sub_line = (
        f"Live: {_fmt_price(live_p, prec)}   |   Cloture ({bar_utc}): {_fmt_price(closed_p, prec)}   |   "
        f"ADX: {analysis.get('adx', 'N/D')}   |   RSI 1h: {analysis.get('rsi_1h', 'N/D')}   |   "
        f"R:R: {analysis.get('rr_struct', 'N/D')}"
    )
    draw.text((MARGIN_L, 38), _ascii_safe(sub_line), fill=TEXT_MUTED, font=font_sub)

    badge_bg, badge_fg = _status_badge_style(status)
    badge_txt = f"{status} ({score}/100)"
    bx1 = IMG_W - 22
    bx0 = bx1 - (len(badge_txt) * 8 + 24)
    draw.rounded_rectangle([bx0, 14, bx1, 44], radius=7, fill=badge_bg)
    draw.text((bx0 + 12, 21), badge_txt, fill=badge_fg, font=font_badge)

    tick_pill = _tick_badge_style(tick_badge)
    if tick_pill is not None:
        t_txt, t_bg, t_fg = tick_pill
        tx1 = bx0 - 10
        tx0 = tx1 - (len(t_txt) * 8 + 20)
        draw.rounded_rectangle([tx0, 14, tx1, 44], radius=7, fill=t_bg)
        draw.text((tx0 + 10, 21), t_txt, fill=t_fg, font=font_badge)

    if not bars:
        draw.text((MARGIN_L + 40, IMG_H // 2 - 12), "Donnees insuffisantes (N/D) pour afficher le graphique.", fill=TEXT_MUTED, font=font_title)
        buf = io.BytesIO()
        img.convert("RGB").save(buf, format="PNG", optimize=True)
        return buf.getvalue()

    plot_w = IMG_W - MARGIN_L - MARGIN_R
    plot_h = IMG_H - MARGIN_T - MARGIN_B
    future_cols = int(bundle.get("future_bars", 14) or 14)
    total_cols = len(bars) + future_cols
    col_step = plot_w / max(total_cols, 1)

    def col_x(idx: float) -> float:
        return MARGIN_L + (idx + 0.5) * col_step

    # Determine price bounds
    vals: list[float] = []
    for b in bars:
        vals.extend([b["low"], b["high"]])
    for s in (bundle.get("tenkan", []), bundle.get("kijun", []), bundle.get("span_a", []), bundle.get("span_b", [])):
        vals.extend(v for v in s if v is not None)

    is_setup = status.startswith(("A+", "B+"))
    if is_setup:
        for key in ("entry_est", "sl_est", "tp1_est", "tp2_est"):
            v = analysis.get(key)
            if v is not None:
                vals.append(float(v))
    else:
        lo_bars = min(b["low"] for b in bars)
        hi_bars = max(b["high"] for b in bars)
        span_bars = max(hi_bars - lo_bars, 1e-6)
        for key in ("ceiling_20", "floor_20", "obstacle"):
            v = analysis.get(key)
            if v is not None and abs(float(v) - (lo_bars + hi_bars) / 2.0) <= span_bars * 1.8:
                vals.append(float(v))

    raw_min = min(vals)
    raw_max = max(vals)
    pad = max((raw_max - raw_min) * 0.08, 1e-6)
    p_min = raw_min - pad
    p_max = raw_max + pad

    def price_y(p: float) -> float:
        ratio = (p - p_min) / max(p_max - p_min, 1e-9)
        return MARGIN_T + plot_h * (1.0 - ratio)

    # Background grid & right axis ticks
    for step_i in range(6):
        frac = step_i / 5.0
        y = MARGIN_T + plot_h * frac
        p_val = p_max - frac * (p_max - p_min)
        draw.line([(MARGIN_L, y), (IMG_W - MARGIN_R, y)], fill=GRID_COLOR, width=1)
        draw.text((IMG_W - MARGIN_R + 8, y - 6), _fmt_price(p_val, prec), fill=TEXT_MUTED, font=font_xs)

    draw.rectangle([MARGIN_L, MARGIN_T, IMG_W - MARGIN_R, IMG_H - MARGIN_B], outline=BORDER_COLOR, width=1)

    # Time axis labels (every 12 bars ~ 1h)
    for idx in range(0, len(bars), 12):
        x = col_x(idx)
        draw.line([(x, MARGIN_T), (x, IMG_H - MARGIN_B)], fill=GRID_COLOR, width=1)
        ts_txt = datetime.fromtimestamp(bars[idx]["ts"], tz=timezone.utc).strftime("%H:%M")
        draw.text((x - 16, IMG_H - MARGIN_B + 8), ts_txt, fill=TEXT_MUTED, font=font_xs)

    # SMC Zones + Ichimoku Kumo
    _draw_zones(ov_draw, bundle.get("zones", {}), total_cols, p_min, p_max, col_x, price_y, font_xs)
    _draw_kumo_and_lines(
        ov_draw,
        draw,
        bundle.get("tenkan", []),
        bundle.get("kijun", []),
        bundle.get("span_a", []),
        bundle.get("span_b", []),
        col_x,
        price_y,
    )

    # TP / SL Position Box for validated setups or Trigger reference lines for PULLBACK/WATCH
    closed_idx = max(0, len(bars) - 2)
    box_x0 = col_x(closed_idx)
    box_x1 = IMG_W - MARGIN_R - 2
    entry_est = analysis.get("entry_est")
    sl_est = analysis.get("sl_est")
    tp1_est = analysis.get("tp1_est")
    tp2_est = analysis.get("tp2_est")
    bias = str(analysis.get("bias", "BUY"))
    trigger_lvl = analysis.get("ceiling_20") if bias == "BUY" else analysis.get("floor_20")

    if is_setup and None not in (entry_est, sl_est, tp1_est):
        ye = price_y(float(entry_est))
        ysl = price_y(float(sl_est))
        ytp1 = price_y(float(tp1_est))
        ytp_top = price_y(float(tp2_est)) if tp2_est is not None else ytp1

        ov_draw.rectangle([box_x0, min(ye, ytp_top), box_x1, max(ye, ytp_top)], fill=TP_BOX_FILL)
        ov_draw.rectangle([box_x0, min(ye, ysl), box_x1, max(ye, ysl)], fill=SL_BOX_FILL)
        ov_draw.line([(box_x0, ye), (box_x1, ye)], fill=ENTRY_LINE, width=1)
        ov_draw.line([(box_x0, ysl), (box_x1, ysl)], fill=SL_LINE, width=2)
        ov_draw.line([(box_x0, ytp1), (box_x1, ytp1)], fill=TP_LINE, width=2)
        if tp2_est is not None:
            ov_draw.line([(box_x0, ytp_top), (box_x1, ytp_top)], fill=TP_LINE, width=1)
    elif status == "PULLBACK" and trigger_lvl is not None and p_min <= float(trigger_lvl) <= p_max:
        ytrig = price_y(float(trigger_lvl))
        for dash_x in range(int(MARGIN_L), int(IMG_W - MARGIN_R), 14):
            ov_draw.line([(dash_x, ytrig), (min(dash_x + 7, IMG_W - MARGIN_R), ytrig)], fill=(255, 179, 0, 190), width=1)

    # Composite translucent layers before drawing candles cleanly on top
    img = Image.alpha_composite(img, overlay)
    draw = ImageDraw.Draw(img)

    # Candlesticks (with live bar highlighted)
    candle_w = max(3, int(col_step * 0.66))
    half_w = candle_w / 2.0
    for idx, b in enumerate(bars):
        xc = col_x(idx)
        yh = price_y(b["high"])
        yl = price_y(b["low"])
        yo = price_y(b["open"])
        yc = price_y(b["close"])
        is_bull = b["close"] >= b["open"]
        col = BULL_CANDLE if is_bull else BEAR_CANDLE
        draw.line([(xc, yh), (xc, yl)], fill=col, width=1)
        top_b = min(yo, yc)
        bot_b = max(yo, yc)
        if bot_b - top_b < 1.5:
            bot_b = top_b + 1.5
        if b.get("is_live"):
            draw.rectangle([xc - half_w, top_b, xc + half_w, bot_b], fill=col, outline=LIVE_BORDER, width=1)
        else:
            draw.rectangle([xc - half_w, top_b, xc + half_w, bot_b], fill=col)

    # Right-axis key price tags & dashed live line
    occupied_y: list[float] = []
    if live_p is not None:
        ylive = price_y(float(live_p))
        for dash_x in range(MARGIN_L, IMG_W - MARGIN_R, 10):
            draw.line([(dash_x, ylive), (min(dash_x + 5, IMG_W - MARGIN_R), ylive)], fill=(0, 176, 255, 160), width=1)
        _draw_price_tag(draw, ylive, f"LIVE {_fmt_price(float(live_p), prec)}", (0, 176, 255, 255), (5, 18, 28, 255), font_axis, occupied_y)

    if is_setup and None not in (entry_est, sl_est, tp1_est):
        _draw_price_tag(draw, price_y(float(entry_est)), f"ENT {_fmt_price(float(entry_est), prec)}", (210, 224, 242, 255), (10, 16, 26, 255), font_xs, occupied_y)
        _draw_price_tag(draw, price_y(float(sl_est)), f"SL {_fmt_price(float(sl_est), prec)}", (242, 54, 69, 255), (255, 255, 255, 255), font_xs, occupied_y)
        _draw_price_tag(draw, price_y(float(tp1_est)), f"TP1 {_fmt_price(float(tp1_est), prec)}", (8, 153, 129, 255), (255, 255, 255, 255), font_xs, occupied_y)
        if tp2_est is not None:
            _draw_price_tag(draw, price_y(float(tp2_est)), f"TP2 {_fmt_price(float(tp2_est), prec)}", (0, 230, 118, 255), (6, 24, 14, 255), font_xs, occupied_y)
    else:
        if status == "PULLBACK" and trigger_lvl is not None and p_min <= float(trigger_lvl) <= p_max:
            _draw_price_tag(draw, price_y(float(trigger_lvl)), f"BRK {_fmt_price(float(trigger_lvl), prec)}", (255, 179, 0, 255), (28, 18, 4, 255), font_xs, occupied_y)
        if closed_p is not None:
            _draw_price_tag(draw, price_y(float(closed_p)), f"CLS {_fmt_price(float(closed_p), prec)}", (60, 74, 96, 255), TEXT_MAIN, font_xs, occupied_y)

    # Compact HUD card top-left (inside chart, transparent-dark backdrop)
    note_txt = _ascii_safe(str(analysis.get("pre_stage_watch") or analysis.get("note") or ""))
    ext = analysis.get("extension_atr")
    ext_txt = f"{ext:+.2f} ATR" if ext is not None else "N/D"
    hud_lines = [
        _ascii_safe(
            f"Nuage: {analysis.get('kumo_state', 'N/D')} | Trigger: {analysis.get('trigger_kind', 'N/D')} | Tenkan/Kijun: {_fmt_price(analysis.get('tenkan'), prec)} / {_fmt_price(analysis.get('kijun'), prec)}"
        ),
        f"Ext: {ext_txt} | BULL FVG: bleu | BEAR FVG: violet",
        f"Info: {note_txt[:84]}",
    ]
    hud_w = min(640, plot_w - 20)
    draw.rounded_rectangle([MARGIN_L + 10, MARGIN_T + 8, MARGIN_L + 10 + hud_w, MARGIN_T + 66], radius=6, fill=(11, 16, 26, 215), outline=BORDER_COLOR, width=1)
    for i, line in enumerate(hud_lines):
        draw.text((MARGIN_L + 18, MARGIN_T + 14 + i * 16), line, fill=TEXT_MAIN if i < 2 else (255, 202, 40, 255), font=font_xs)

    # Footer watermark
    draw.text(
        (MARGIN_L, IMG_H - 22),
        "Antigravity Deriv Sniper v2.9 | Memoire 50h SMC + 10j 1h FVG + Ichimoku | Prop-Firm 30$ (1R=2.50$, max 6$)",
        fill=TEXT_MUTED,
        font=font_xs,
    )

    buf = io.BytesIO()
    img.convert("RGB").save(buf, format="PNG", optimize=True)
    return buf.getvalue()
