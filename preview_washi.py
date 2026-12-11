"""方向 A「和纸番付 / 祭典成绩簿」样稿。

只输出两张样稿，不覆盖 assets/ 下的正式看板：
    assets/preview-rating-a.png
    assets/preview-top20-a.png

视觉铁律：零发光、零渐变线条、零半透明面板。全部用专色实色套印，
底纸取自 assets/art/washi/washi-paper.jpg。
"""

import json
import math
from pathlib import Path

from render_dashboard import (axis_ticks, clip, load_history, num, short_date,
                              signed)
from render_png import render_html_to_png

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT / "records"
ASSETS = ROOT / "assets"
WASHI = ASSETS / "art" / "washi"

SCALE = 2

# ---- 专色（套印四色）-------------------------------------------------------
SUMI = "#1A1A1A"     # 墨黑：正文、数字、框线
SUMI2 = "#5B554B"    # 次墨：注记、刻度
HAIR = "#C9BFA8"     # 淡墨：罫線、网格
SHU = "#D7352B"      # 印泥朱红：最新、头名、涨幅
AI = "#1F4E8C"       # 靛蓝：起点、辅色
PAPER = "#F3EDE0"    # 纸色：反白字

SERIF = ('"Noto Serif SC","Source Han Serif SC","Songti SC","SimSun",serif')
GOTHIC = ('"Noto Sans SC","Yu Gothic","Microsoft YaHei","PingFang SC",'
          'sans-serif')

DIMS = ["体力", "高速力", "爆发力", "精度力", "节奏处理", "复合处理"]
RADAR_MIN, RADAR_MAX, RADAR_STEP = 5.0, 10.0, 1.0

# 木版鼓面实测：画布 1024，外径 927，鼓皮直径 865。
DRUM_CANVAS, DRUM_OUTER, DRUM_FACE = 1024, 927, 865


# --------------------------------------------------------------------------
# 基础图元
# --------------------------------------------------------------------------

def t(x, y, content, size, fill=SUMI, weight=400, anchor="start", face=SERIF):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}" '
            f'font-family=\'{face}\'>{content}</text>')


def vtext(x, y, content, size, fill=SUMI, weight=600, leading=None, face=SERIF):
    """縦書き：逐字换行，保证任何渲染器下都成立。"""
    step = leading or size * 1.12
    return "".join(t(x, y + i * step, ch, size, fill, weight, "middle", face)
                   for i, ch in enumerate(content))


def hline(x0, x1, y, stroke=SUMI, width=1.0):
    return (f'<line x1="{x0:.1f}" y1="{y:.1f}" x2="{x1:.1f}" y2="{y:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"/>')


def vline(x, y0, y1, stroke=SUMI, width=1.0):
    return (f'<line x1="{x:.1f}" y1="{y0:.1f}" x2="{x:.1f}" y2="{y1:.1f}" '
            f'stroke="{stroke}" stroke-width="{width}"/>')


def komochi_waku(width, height, inset=22, gap=7):
    """子持枠：外粗内细的双墨线版框。"""
    inner = inset + gap
    return (f'<rect x="{inset}" y="{inset}" width="{width - inset * 2}" '
            f'height="{height - inset * 2}" fill="none" stroke="{SUMI}" '
            f'stroke-width="3"/>'
            f'<rect x="{inner}" y="{inner}" width="{width - inner * 2}" '
            f'height="{height - inner * 2}" fill="none" stroke="{SUMI}" '
            f'stroke-width="1"/>')


def title_slip(x, y, content, size=12, box_w=28, box_h=62):
    """題簽：朱框竖排小签，页眉左侧的印刷品记号。"""
    parts = [f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" '
             f'fill="none" stroke="{SHU}" stroke-width="1.5"/>']
    step = size * 1.16
    top = y + (box_h - step * (len(content) - 1)) / 2 + size * 0.36
    parts.append(vtext(x + box_w / 2, top, content, size, SHU, 600, step))
    return "".join(parts)


def seal(x, y, size=24, glyph="鼓"):
    """朱红落款印。"""
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" fill="{SHU}"/>'
            f'<rect x="{x + 2.5}" y="{y + 2.5}" width="{size - 5}" '
            f'height="{size - 5}" fill="none" stroke="{PAPER}" stroke-width="0.9"/>'
            f'<text x="{x + size / 2:.1f}" y="{y + size / 2 + 4.6:.1f}" '
            f'font-size="13" fill="{PAPER}" font-weight="600" '
            f'text-anchor="middle" font-family=\'{SERIF}\'>{glyph}</text>')


def crown(cx, cy, scale=1.0, color=SUMI):
    pts = [(-7, 4), (-7, -3), (-3.5, 0.5), (0, -5), (3.5, 0.5), (7, -3), (7, 4)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{cx + px * scale:.1f},"
                    f"{cy + py * scale:.1f}" for i, (px, py) in enumerate(pts))
    return f'<path d="{path} Z" fill="{color}"/>'


def svg_open(width, height, title, desc):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}" role="img" aria-labelledby="t d" '
            f'style="position:absolute;left:0;top:0">'
            f'<title id="t">{title}</title><desc id="d">{desc}</desc>'
            '<defs>'
            # 套印网线：实色底 + 朱红斜线，不用任何透明度。
            '<pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)">'
            f'<rect width="6" height="6" fill="#F4E2D8"/>'
            f'<line x1="0" y1="0" x2="0" y2="6" stroke="{SHU}" stroke-width="1.5"/>'
            '</pattern>'
            '</defs>')


# --------------------------------------------------------------------------
# 样稿一：能力番付
# --------------------------------------------------------------------------

def build_rating(history):
    snaps = history["snapshots"]
    first, last = snaps[0], snaps[-1]
    width, height = 1200, 700
    out = [svg_open(
        width, height,
        f"Rating V2 能力番付 {first['date']} 至 {last['date']}",
        "左为木版鼓面六维能力雷达，靛蓝虚线为最早快照，朱红网线为最新快照；"
        "右为 Rating V2 总分与前 20 末位走势。")]

    out.append(komochi_waku(width, height))
    out.append(title_slip(48, 44, "能力番付"))
    out.append(t(92, 86, "Rating V2 能力番付", 30, SUMI, 700))
    out.append(t(width - 48, 82, f"{first['date']} 至 {last['date']}",
                 13, SUMI2, 400, "end", GOTHIC))
    out.append(hline(48, width - 48, 112, SUMI, 2.2))
    out.append(hline(48, width - 48, 117, SUMI, 0.9))

    # ---- 鼓面雷达 --------------------------------------------------------
    cx, cy, r_drum, r_max, r_label = 310, 356, 160, 126, 186

    dim_values = [s["dims"][d] for s in snaps for d in DIMS]
    radar_min = min(RADAR_MIN, float(math.floor(min(dim_values))))
    radar_max = max(RADAR_MAX, float(math.ceil(max(dim_values))))

    def polar(radius, index):
        angle = math.radians(-90 + index * 60)
        return cx + radius * math.cos(angle), cy + radius * math.sin(angle)

    def radius_of(value):
        return (value - radar_min) / (radar_max - radar_min) * r_max

    rings = []
    value = radar_min + RADAR_STEP
    while value <= radar_max + 1e-9:
        rings.append(value)
        value += RADAR_STEP

    for ring in rings:
        out.append(f'<circle cx="{cx}" cy="{cy}" r="{radius_of(ring):.1f}" '
                   f'fill="none" stroke="{SUMI2}" stroke-width="0.8"/>')
    for i in range(6):
        px, py = polar(r_max, i)
        out.append(vline(cx, cy, cy, SUMI2) if False else
                   f'<line x1="{cx}" y1="{cy}" x2="{px:.1f}" y2="{py:.1f}" '
                   f'stroke="{HAIR}" stroke-width="0.9"/>')

    # 刻度标在 60° 方位，避开六条轴线与顶点。
    tick_angle = math.radians(60)
    stride = 1 if len(rings) <= 6 else 2
    for index, ring in enumerate(rings):
        if index % stride:
            continue
        inset = radius_of(ring) - 8
        out.append(t(cx + inset * math.cos(tick_angle),
                     cy + inset * math.sin(tick_angle) + 3.6,
                     num(ring, 0), 10, SUMI2, 400, "middle", GOTHIC))

    def polygon(snap):
        return " ".join(
            f"{polar(radius_of(snap['dims'][d]), i)[0]:.1f},"
            f"{polar(radius_of(snap['dims'][d]), i)[1]:.1f}"
            for i, d in enumerate(DIMS))

    out.append(f'<polygon points="{polygon(last)}" fill="url(#hatch)"/>')
    out.append(f'<polygon points="{polygon(first)}" fill="none" stroke="{AI}" '
               f'stroke-width="1.8" stroke-dasharray="5 4" stroke-linejoin="round"/>')
    out.append(f'<polygon points="{polygon(last)}" fill="none" stroke="{SHU}" '
               f'stroke-width="2.2" stroke-linejoin="round"/>')

    for i, d in enumerate(DIMS):
        val = last["dims"][d]
        delta = signed(val - first["dims"][d])
        lx, ly = polar(r_label, i)
        px, py = polar(radius_of(val), i)
        out.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="3.6" fill="{SHU}"/>')
        if i == 0:
            out.append(t(lx, ly - 30, d, 13, SUMI2, 400, "middle", GOTHIC))
            out.append(t(lx, ly - 8, num(val), 22, SUMI, 700, "middle"))
            out.append(t(lx, ly + 11, delta, 12, SHU, 600, "middle", GOTHIC))
        elif i == 3:
            out.append(t(lx, ly + 18, d, 13, SUMI2, 400, "middle", GOTHIC))
            out.append(t(lx, ly + 42, num(val), 22, SUMI, 700, "middle"))
            out.append(t(lx, ly + 60, delta, 12, SHU, 600, "middle", GOTHIC))
        else:
            anchor = "start" if i in (1, 2) else "end"
            tx = lx + 10 if anchor == "start" else lx - 10
            out.append(t(tx, ly - 8, d, 13, SUMI2, 400, anchor, GOTHIC))
            out.append(t(tx, ly + 16, num(val), 22, SUMI, 700, anchor))
            out.append(t(tx, ly + 34, delta, 12, SHU, 600, anchor, GOTHIC))

    out.append(f'<line x1="{cx - 118}" y1="622" x2="{cx - 94}" y2="622" '
               f'stroke="{AI}" stroke-width="1.8" stroke-dasharray="5 4"/>')
    out.append(t(cx - 88, 626, first["date"], 12, SUMI2, 400, "start", GOTHIC))
    out.append(f'<line x1="{cx + 6}" y1="622" x2="{cx + 30}" y2="622" '
               f'stroke="{SHU}" stroke-width="2.2"/>')
    out.append(t(cx + 36, 626, f"{last['date']} 最新", 12, SUMI2, 400, "start", GOTHIC))
    out.append(t(cx, 648,
                 "环线 " + " / ".join(num(r, 0) for r in rings) + f"，圆心 {num(radar_min, 1)}",
                 11, SUMI2, 400, "middle", GOTHIC))

    # ---- 右侧：主次悬殊的大号总分 -----------------------------------------
    rx0, rx1 = 600, width - 48
    out.append(t(rx0, 158, "Rating V2 总分", 13, SUMI2, 400, "start", GOTHIC))
    out.append(t(rx0, 246, num(last["rating"]), 92, SUMI, 700))
    out.append(t(rx0, 274, signed(last["rating"] - first["rating"])
                 + f" 较 {short_date(first['date'])}", 14, SHU, 600, "start", GOTHIC))

    floor_first, floor_last = first.get("top20_floor"), last.get("top20_floor")
    if floor_first is None or floor_last is None:
        floor_sub = "—"
    else:
        floor_sub = signed(floor_last - floor_first)
    out.append(vline(846, 148, 240, HAIR, 1))
    out.append(t(866, 158, "前 20 末位", 13, SUMI2, 400, "start", GOTHIC))
    out.append(t(866, 208, num(floor_last) if floor_last is not None else "—",
                 44, SUMI, 700))
    out.append(t(866, 232, floor_sub, 12, SHU, 600, "start", GOTHIC))

    dan = last.get("dan") or first.get("dan")
    if dan:
        out.append(t(1108, 142, "段位", 11, SUMI2, 400, "middle", GOTHIC))
        out.append(f'<rect x="1088" y="150" width="40" height="86" fill="none" '
                   f'stroke="{SUMI}" stroke-width="1.5"/>')
        step = 26
        top = 150 + (86 - step * (len(dan) - 1)) / 2 + 8
        out.append(vtext(1108, top, dan, 22, SUMI, 700, step))
        out.append(t(1108, 254, f"记于 {short_date(first['date'])}",
                     10, SUMI2, 400, "middle", GOTHIC))

    # ---- 走势：罫線网格 + 实色折线 ----------------------------------------
    out.append(hline(rx0, rx1, 296, HAIR, 1))
    out.append(t(rx0, 324, "总分与前 20 末位走势", 14, SUMI, 700))
    out.append(f'<line x1="{rx1 - 148}" y1="320" x2="{rx1 - 128}" y2="320" '
               f'stroke="{SHU}" stroke-width="2.2"/>')
    out.append(t(rx1 - 122, 324, "总分", 12, SUMI2, 400, "start", GOTHIC))
    out.append(f'<line x1="{rx1 - 78}" y1="320" x2="{rx1 - 58}" y2="320" '
               f'stroke="{AI}" stroke-width="1.6" stroke-dasharray="5 4"/>')
    out.append(t(rx1 - 52, 324, "末位", 12, SUMI2, 400, "start", GOTHIC))

    px0, px1, py0, py1 = 652, 1140, 350, 560
    series = [s["rating"] for s in snaps]
    series += [s["top20_floor"] for s in snaps if s.get("top20_floor") is not None]
    lo, hi = min(series), max(series)
    pad = max(0.05, (hi - lo) * 0.3)
    v_lo, v_hi = lo - pad, hi + pad
    ticks, decimals = axis_ticks(v_lo, v_hi)

    def x_of(index):
        if len(snaps) == 1:
            return (px0 + px1) / 2
        return px0 + index * (px1 - px0) / (len(snaps) - 1)

    def y_of(val):
        return py1 - (val - v_lo) / (v_hi - v_lo) * (py1 - py0)

    for tick in ticks:
        ty = y_of(tick)
        out.append(hline(px0, px1, ty, HAIR, 0.9))
        out.append(t(px0 - 12, ty + 4, num(tick, decimals), 11, SUMI2, 400, "end", GOTHIC))
    out.append(vline(px0, py0 - 6, py1, SUMI, 1.2))
    out.append(hline(px0, px1, py1, SUMI, 1.2))

    floor_pts = [(x_of(i), y_of(s["top20_floor"])) for i, s in enumerate(snaps)
                 if s.get("top20_floor") is not None]
    if len(floor_pts) > 1:
        out.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in floor_pts) +
                   f'" fill="none" stroke="{AI}" stroke-width="1.6" '
                   f'stroke-dasharray="5 4" stroke-linejoin="round"/>')
    rating_pts = [(x_of(i), y_of(s["rating"])) for i, s in enumerate(snaps)]
    if len(rating_pts) > 1:
        out.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in rating_pts) +
                   f'" fill="none" stroke="{SHU}" stroke-width="2.2" stroke-linejoin="round"/>')

    label_step = 1 if len(snaps) <= 1 else max(1, math.ceil(52 * (len(snaps) - 1) / (px1 - px0)))
    for i, snap in enumerate(snaps):
        x = x_of(i)
        anchor = "start" if i == 0 else "end" if i == len(snaps) - 1 else "middle"
        show = (i == 0) or (i == len(snaps) - 1) or (
            i % label_step == 0 and (len(snaps) - 1 - i) >= label_step / 2)
        ry = y_of(snap["rating"])
        out.append(f'<circle cx="{x:.1f}" cy="{ry:.1f}" r="3.4" fill="{SHU}"/>')
        if show:
            out.append(t(x, ry - 11, num(snap["rating"]), 12, SUMI, 700, anchor))
        if snap.get("top20_floor") is not None:
            fy = y_of(snap["top20_floor"])
            out.append(f'<circle cx="{x:.1f}" cy="{fy:.1f}" r="2.8" fill="{AI}"/>')
            if show:
                out.append(t(x, fy + 19, num(snap["top20_floor"]), 11, SUMI2, 400, anchor, GOTHIC))
        if show:
            out.append(t(x, py1 + 20, short_date(snap["date"]), 11, SUMI2, 400, "middle", GOTHIC))

    out.append(seal(48, 626))
    out.append(t(width - 48, 640,
                 f"共 {len(snaps)} 个快照，数值取自 README 各日 Rating V2 表",
                 11, SUMI2, 400, "end", GOTHIC))
    out.append("</svg>")

    drum_px = 2 * r_drum * DRUM_CANVAS / DRUM_OUTER
    art = [f'<img src="art/washi/drum-woodblock.png" '
           f'style="left:{cx - drum_px / 2:.1f}px;top:{cy - drum_px / 2:.1f}px;'
           f'width:{drum_px:.1f}px;height:{drum_px:.1f}px">']
    return {"name": "preview-rating-a", "width": width, "height": height,
            "svg": "".join(out), "art": art}


# --------------------------------------------------------------------------
# 样稿二：王牌番付
# --------------------------------------------------------------------------

def build_top20(data):
    entries = [e for e in (data.get("entries") or [])
               if isinstance(e.get("rating"), (int, float))]
    if not entries:
        raise ValueError("top20-rating.json 没有可用的 entries")
    entries.sort(key=lambda e: e["rating"], reverse=True)
    width, height = 1200, 700
    col_w, col_xs = 530, (48, 610)
    bar_x, bar_w = 392, 64
    text_w = bar_x - 58 - 12

    ratings = [e["rating"] for e in entries]
    axis_lo = min(8.0, float(math.floor(min(ratings))))
    axis_hi = max(9.5, float(math.ceil(max(ratings))))

    out = [svg_open(
        width, height,
        f"Rating V2 王牌番付 {data.get('date', '')}",
        f"按单曲 Rating 降序的前 {len(entries)} 张谱面，左列第 1–10 位，右列第 11–20 位。")]
    out.append(komochi_waku(width, height))
    out.append(title_slip(48, 44, "王牌番付"))
    out.append(t(92, 86, "Rating V2 王牌番付", 30, SUMI, 700))
    out.append(hline(48, 880, 112, SUMI, 2.2))
    out.append(hline(48, 880, 117, SUMI, 0.9))
    out.append(t(92, 144,
                 f"{data.get('date', '')} · 总分 {num(data['overall'])} · "
                 f"前 20 末位 {num(data['floor'])} · 取单曲 Rating 最高的前 {len(entries)} 张",
                 13, SUMI2, 400, "start", GOTHIC))

    for label, col_x in zip(("第 1 – 10 位", "第 11 – 20 位"), col_xs):
        out.append(t(col_x, 178, label, 12, SUMI2, 400, "start", GOTHIC))
    out.append(hline(48, width - 48, 188, SUMI, 1.2))
    out.append(vline(600, 166, 634, SUMI, 2))

    y0, pitch = 224, 44
    for column, col_x in enumerate(col_xs):
        chunk = entries[column * 10:(column + 1) * 10]
        for row, entry in enumerate(chunk):
            y = y0 + row * pitch
            rank = entry.get("rank", column * 10 + row + 1)
            if rank == 1:
                out.append(f'<rect x="{col_x + 4}" y="{y - 24}" width="34" '
                           f'height="32" fill="{SHU}"/>')
                out.append(t(col_x + 32, y, str(rank), 22, PAPER, 700, "end"))
                out.append(hline(col_x, col_x + col_w, y + 24, SHU, 2))
            else:
                out.append(t(col_x + 32, y, str(rank), 22,
                             SUMI if rank <= 3 else SUMI2, 700, "end"))

            crown_kind = (entry.get("crown") or "").strip()
            if crown_kind in ("金", "银"):
                out.append(crown(col_x + 46, y - 6, 0.72, SHU if crown_kind == "金" else SUMI2))

            out.append(t(col_x + 58, y, clip(str(entry.get("title", "")), text_w, 16),
                         16, SUMI, 700))
            acc = entry.get("acc")
            acc_part = f"准度 {num(acc)}% · " if isinstance(acc, (int, float)) else ""
            meta = (f"★{entry.get('stars', '?')} {entry.get('face', '')} · {acc_part}"
                    f"良 {entry.get('good', '?')} · 可 {entry.get('ok', '?')} · "
                    f"不可 {entry.get('ng', '?')}")
            out.append(t(col_x + 58, y + 16, clip(meta, text_w, 11), 11, SUMI2, 400,
                         "start", GOTHIC))

            ratio = (entry["rating"] - axis_lo) / (axis_hi - axis_lo)
            fill_w = max(2.0, bar_w * min(1.0, max(0.0, ratio)))
            out.append(f'<rect x="{col_x + bar_x}" y="{y - 12}" width="{bar_w}" height="9" '
                       f'fill="none" stroke="{SUMI}" stroke-width="1"/>')
            out.append(f'<rect x="{col_x + bar_x}" y="{y - 12}" width="{fill_w:.1f}" '
                       f'height="9" fill="{SHU if rank == 1 else SUMI}"/>')
            out.append(t(col_x + col_w, y, num(entry["rating"]), 20,
                         SHU if rank == 1 else SUMI, 700, "end"))

        out.append(hline(col_x, col_x + col_w, y0 + (len(chunk) - 1) * pitch + 26, SUMI, 1.2))

    out.append(seal(48, 640))
    out.append(t(width - 48, 656,
                 f"实色条量程 {num(axis_lo, 1)} – {num(axis_hi, 1)} · "
                 "数据取自 records/top20-rating.json",
                 11, SUMI2, 400, "end", GOTHIC))
    out.append("</svg>")

    art = ['<img src="art/washi/accent-woodblock.png" '
           'style="left:900px;top:20px;width:320px;height:160px">']
    return {"name": "preview-top20-a", "width": width, "height": height,
            "svg": "".join(out), "art": art}


# --------------------------------------------------------------------------
# 合成
# --------------------------------------------------------------------------

STYLE = """
html,body{margin:0;padding:0;background:#EDE6D6;overflow:hidden}
.card{position:relative;overflow:hidden;background:#EDE6D6}
.card img{position:absolute;display:block}
"""


def compose(card):
    parts = ['<!doctype html><html><head><meta charset="utf-8"><style>', STYLE,
             '</style></head><body>',
             f'<div class="card" style="width:{card["width"]}px;'
             f'height:{card["height"]}px">',
             f'<img src="art/washi/washi-paper.jpg" style="left:0;top:0;'
             f'width:{card["width"]}px;height:{card["height"]}px">']
    parts += card["art"]
    parts.append(card["svg"])
    parts.append("</div></body></html>")
    return "".join(parts)


def main():
    history = load_history()
    cards = [build_rating(history)]

    top20_path = RECORDS / "top20-rating.json"
    if not top20_path.exists():
        raise FileNotFoundError(f"找不到 {top20_path}")
    cards.append(build_top20(json.loads(top20_path.read_text(encoding="utf-8"))))

    ASSETS.mkdir(exist_ok=True)
    for card in cards:
        missing = [n for n in _art_refs(card) if not (ASSETS / "art" / "washi" / n).is_file()]
        if missing:
            print(f"警告：{card['name']} 缺少素材 {missing}")
        out = ASSETS / f"{card['name']}.png"
        render_html_to_png(compose(card), out, card["width"], card["height"], SCALE)
        print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1024:.0f} KB")


def _art_refs(card):
    refs = ["washi-paper.jpg"]
    for item in card.get("art", ()):
        for token in item.split('"'):
            if token.startswith("art/washi/"):
                refs.append(token[len("art/washi/"):])
    return refs


if __name__ == "__main__":
    main()
