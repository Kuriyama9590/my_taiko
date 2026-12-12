#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 records/ 下的成绩数据重绘成可嵌进 README 的高清 PNG 看板。

数据层仍是标准 SVG（随数据变化、需要 1px 级锐利），背景与前景装饰用画师
提供的和风太鼓插画素材，最后交给 render_png.py 用本机 Chrome / Edge 无头渲染
成 2x PNG。只依赖 Python 标准库与同目录的 render_png.py。

用法：
    python render_dashboard.py
"""

import csv
import json
import math
import sys
from html import escape
from pathlib import Path

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT / "records"
ASSETS = ROOT / "assets"
ART = ASSETS / "art"

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

SCALE = 2
MAX_PNG_BYTES = 2_000_000

# 画风：太鼓红蓝霓虹 + 和风。Don 朱红对 Ka 霓虹青蓝，金冠与里程碑用鎏金。
NIGHT = "#0A0E1A"
HAIRLINE = "#2A3556"
SPOKE = "#1F2942"
TRACK = "#1E2740"
DON = "#FF4D4F"
KA = "#2CE5E0"
KA_DIM = "#2A8C96"
GOLD = "#FFC53D"
SILVER = "#B8C4DA"
RAINBOW = "#EBA7FF"
NOCROWN = "#7C879E"
UNPLAYED = "#33405F"
INK = "#F2F5FA"
DIM = "#9AA5BC"
SEAL = "#E8382F"    # 朱红印泥
SEAL_INK = "#FFF1EC"

# Bahnschrift / DIN Alternate 负责数字（仪表盘式的窄体无衬线），
# 中文回落到系统黑体，两种角色区分明确。
FONT = ("Bahnschrift, 'DIN Alternate', 'Segoe UI', 'Helvetica Neue', "
        "'PingFang SC', 'Microsoft YaHei', 'Noto Sans SC', sans-serif")

DIMS = ["体力", "高速力", "爆发力", "精度力", "节奏处理", "复合处理"]
RADAR_MIN = 5.0
RADAR_MAX = 10.0
RADAR_STEP = 1.0

# drum-face.png 里鼓面外径占 1024 画布的像素数（实测 941）。
DRUM_CANVAS = 1024
DRUM_OUTER = 941

CROWN_BUCKETS = {"虹": "虹冠", "金": "金冠", "银": "银冠"}
CLEARED_BUCKETS = (*CROWN_BUCKETS.values(), "无冠")
BUCKETS = (*CLEARED_BUCKETS, "已玩未通关", "未游玩")
FILLS = {"虹冠": RAINBOW, "金冠": GOLD, "银冠": SILVER, "无冠": NOCROWN,
         "未游玩": UNPLAYED}

# ★10 难度档位，从难到易。数据里出现表外档位时追加在末尾。
TIER_ORDER = ["SS", "地力S+", "地力S", "地力A+", "地力A", "地力B", "地力C",
              "地力D", "地力E", "地力F", "个人差S+", "个人差S", "个人差A+",
              "个人差A", "个人差B", "个人差C", "个人差D", "个人差E", "未分类"]

STEP_CANDIDATES = (1, 1.5, 2, 2.5, 3, 4, 5, 7.5, 10)

TITLE_X = 92


def warn(message):
    print(f"警告：{message}", file=sys.stderr)


def num(value, digits=2):
    return f"{value:.{digits}f}"


def signed(value, digits=2):
    if abs(value) < 10 ** -(digits + 1):
        return "±" + num(0, digits)
    return ("+" if value > 0 else "\u2212") + num(abs(value), digits)


def short_date(date):
    return date[5:]


def clip(value, max_px, size):
    """按字宽粗估后截断并加省略号，全角字算 1em，其余算 0.56em。"""
    def width(s):
        return sum(1.0 if ord(ch) > 0x2E80 else 0.56 for ch in s) * size
    if width(value) <= max_px:
        return value
    kept = ""
    for ch in value:
        if width(kept + ch) + 0.6 * size > max_px:
            break
        kept += ch
    return kept + "…"


def nice_step(span, target):
    raw = span / target if span > 0 else 1.0
    magnitude = 10 ** math.floor(math.log10(raw))
    for factor in STEP_CANDIDATES:
        if factor * magnitude >= raw:
            return factor * magnitude
    return 10 * magnitude


def axis_ticks(lo, hi, target=5, max_ticks=6):
    """在 [lo, hi] 内取整齐的刻度，返回 (刻度列表, 小数位数)。"""
    step = nice_step(hi - lo, target)
    while True:
        ticks = []
        current = math.ceil(lo / step - 1e-9) * step
        while current <= hi + 1e-9:
            ticks.append(round(current, 6))
            current += step
        if len(ticks) <= max_ticks:
            break
        step = nice_step(step * 1.5, 1)
    decimals = max(0, -int(math.floor(math.log10(step))))
    if abs(step * 10 ** decimals - round(step * 10 ** decimals)) > 1e-9:
        decimals += 1
    return ticks, decimals


# --------------------------------------------------------------------------
# SVG 片段
# --------------------------------------------------------------------------

def text(x, y, content, size, fill, weight=400, anchor="start"):
    return (f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{fill}" '
            f'font-weight="{weight}" text-anchor="{anchor}">{escape(content)}</text>')


def svg_head(width, height, title, desc):
    """数据层的 SVG 开头：标题、描述与霓虹辉光滤镜。"""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'width="{width}" height="{height}" role="img" aria-labelledby="t d" '
        f'font-family="{FONT}" style="position:absolute;left:0;top:0">'
        f'<title id="t">{escape(title)}</title>'
        f'<desc id="d">{escape(desc)}</desc>'
        '<defs>'
        f'<linearGradient id="split" x1="0" y1="0" x2="1" y2="0">'
        f'<stop offset="0" stop-color="{DON}"/><stop offset="1" stop-color="{KA}"/></linearGradient>'
        f'<filter id="neon" filterUnits="userSpaceOnUse" x="0" y="0" '
        f'width="{width}" height="{height}">'
        '<feGaussianBlur in="SourceGraphic" stdDeviation="2.5" result="tight"/>'
        '<feGaussianBlur in="SourceGraphic" stdDeviation="8" result="wide"/>'
        '<feMerge><feMergeNode in="wide"/><feMergeNode in="tight"/>'
        '<feMergeNode in="SourceGraphic"/></feMerge></filter>'
        '</defs>'
    )


def divider(width):
    """标题下的红蓝霓虹分隔线，两端用和风菱花收口。"""
    y = 111.75
    parts = [f'<rect x="48" y="111" width="{width - 96}" height="1.5" fill="url(#split)"/>']
    for x in (48, width - 48):
        parts.append(f'<path d="M{x},{y - 6:.2f} L{x + 6},{y:.2f} L{x},{y + 6:.2f} '
                     f'L{x - 6},{y:.2f} Z" fill="{NIGHT}" stroke="{GOLD}" stroke-width="1.3"/>')
        parts.append(f'<circle cx="{x}" cy="{y:.2f}" r="1.6" fill="{GOLD}"/>')
    return "".join(parts)


def seal(x, y, size=22, glyph="鼓", font_size=13):
    """朱红和风落款小方印。"""
    return (f'<rect x="{x}" y="{y}" width="{size}" height="{size}" rx="3" fill="{SEAL}"/>'
            f'<rect x="{x + 2}" y="{y + 2}" width="{size - 4}" height="{size - 4}" rx="1.5" '
            f'fill="none" stroke="{SEAL_INK}" stroke-opacity="0.5" stroke-width="0.9"/>'
            + text(x + size / 2, y + size / 2 + font_size * 0.38,
                   glyph, font_size, SEAL_INK, 600, "middle"))


def completion_seal(x, y):
    size = 55
    if not (ART / "seal.png").is_file():
        return seal(x, y, size, "全通", 17)
    return (f'<rect x="{x + 3}" y="{y + 3}" width="49" height="49" rx="5" fill="#67191E"/>'
            f'<image href="art/seal.png" x="{x}" y="{y}" width="{size}" height="{size}"/>'
            + text(x + size / 2, y + size / 2 + 6.5, "全通", 17, SEAL_INK, 700, "middle"))


def crown_icon(cx, cy, scale=1.0, color=GOLD):
    points = [(-9, 5), (-9, -3), (-4.5, 1), (0, -6), (4.5, 1), (9, -3), (9, 5)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{cx + x * scale:.1f},{cy + y * scale:.1f}"
                    for i, (x, y) in enumerate(points))
    return f'<path d="{path} Z" fill="{color}"/>'


def finish(head, under, body, glow, texts):
    """按「底层辉光 → 图形 → 顶层辉光 → 文字」的顺序收尾，文字永远在最上。"""
    out = [head]
    if under:
        out.append(f'<g filter="url(#neon)">' + "".join(under) + '</g>')
    out += body
    if glow:
        out.append(f'<g filter="url(#neon)">' + "".join(glow) + '</g>')
    out += texts
    out.append("</svg>")
    return "".join(out)


# --------------------------------------------------------------------------
# 合成
# --------------------------------------------------------------------------

STYLE = """
html,body{margin:0;padding:0;background:#0A0E1A;overflow:hidden}
.card{position:relative;overflow:hidden;background:#0A0E1A}
.card img{position:absolute;display:block}
.veil{position:absolute;inset:0;background:rgba(8,11,20,.28)}
.rating-dashboard .veil{background:rgba(8,11,20,.40)}
.hdr{position:absolute;left:0;top:0;width:100%;height:124px;
background:linear-gradient(180deg,rgba(8,11,20,.90) 0%,rgba(8,11,20,.66) 55%,rgba(8,11,20,0) 100%)}
.ftr{position:absolute;left:0;bottom:0;width:100%;height:76px;
background:linear-gradient(0deg,rgba(8,11,20,.90) 0%,rgba(8,11,20,.58) 58%,rgba(8,11,20,0) 100%)}
.edge{position:absolute;top:0;height:100%;width:15%}
.edge.l{left:0;background:linear-gradient(90deg,rgba(8,11,20,.78) 0%,rgba(8,11,20,.44) 46%,rgba(8,11,20,0) 100%)}
.edge.r{right:0;background:linear-gradient(270deg,rgba(8,11,20,.78) 0%,rgba(8,11,20,.44) 46%,rgba(8,11,20,0) 100%)}
.panel{position:absolute;background:rgba(9,13,24,.58);
border:1px solid rgba(255,197,61,.14);border-radius:12px}
.frame{position:absolute;inset:8px 8px 5px;border:1px solid rgba(255,197,61,.23);
border-radius:12px;box-shadow:inset 0 0 0 3px rgba(2,5,10,.5)}
"""


def compose(card):
    """把底图、压暗层、玻璃面板、前景件与数据层拼成一页 HTML。"""
    width, height = card["width"], card["height"]
    bg, bg_w, bg_h = card["bg"]
    parts = [
        '<!doctype html><html><head><meta charset="utf-8"><style>', STYLE,
        '</style></head><body>',
        f'<div class="card {card["name"]}" style="width:{width}px;height:{height}px">',
        f'<img src="art/{bg}" style="left:0;top:0;width:{bg_w}px;height:{bg_h}px">',
        '<div class="veil"></div><div class="edge l"></div><div class="edge r"></div>',
        '<div class="hdr"></div><div class="ftr"></div>',
    ]
    for x, y, w, h in card.get("panels", ()):
        parts.append(f'<div class="panel" style="left:{x}px;top:{y}px;'
                     f'width:{w}px;height:{h}px"></div>')
    parts.append('<div class="frame"></div>')
    parts.extend(corner_art(width, height))
    parts += card.get("art", ())
    parts.append(card["svg"])
    parts.append("</div></body></html>")
    return "".join(parts)


def title_art():
    """标题左侧的朱红提灯小图标。"""
    return '<img src="art/lantern.png" style="left:44px;top:36px;width:32px;height:48px">'


def optional_art(name, x, y, width, height, style=""):
    """按原比例贴透明装饰。缺少素材时保留底图与数据层。"""
    if not (ART / name).is_file():
        return ""
    return (f'<img src="art/{name}" alt="" style="left:{x}px;top:{y}px;'
            f'width:{width}px;height:{height}px;{style}">')


def corner_art(width, height):
    size, inset = 38, 4
    for x, sx in ((inset, 1), (width - size - inset, -1)):
        for y, sy in ((inset, 1), (height - size - inset, -1)):
            yield optional_art("corner-ornament.png", x, y, size, size,
                               f"opacity:.82;transform:scale({sx},{sy})")


# --------------------------------------------------------------------------
# 数据读取
# --------------------------------------------------------------------------

def load_history():
    data = json.loads(RECORDS.joinpath("rating-history.json").read_text(encoding="utf-8"))
    snaps = data.get("snapshots") or []
    if not snaps:
        raise ValueError("records/rating-history.json 的 snapshots 为空，无法生成看板")
    for index, snap in enumerate(snaps):
        if not snap.get("date") or not isinstance(snap.get("rating"), (int, float)):
            raise ValueError(f"第 {index + 1} 条快照缺少 date 或 rating：{snap!r}")
        dims = snap.get("dims") or {}
        missing = [d for d in DIMS if not isinstance(dims.get(d), (int, float))]
        if missing:
            raise ValueError(f"{snap['date']} 快照缺少维度 {missing}")
    return data


def cell(row, key):
    return (row.get(key) or "").strip()


def classify(row):
    """把一行归到一个进度桶。皇冠列空白不再误判成银冠。"""
    status, crown = cell(row, "游玩状态"), cell(row, "皇冠")
    if status == "已通关":
        return CROWN_BUCKETS.get(crown, "无冠")
    if status == "已玩未通关":
        return "已玩未通关"
    if status not in ("截至快照无记录", ""):
        warn(f"未知游玩状态「{status}」，按未游玩计：{cell(row, '曲名')}")
    return "未游玩"


REQUIRED_CSV_COLUMNS = ("星级", "谱面", "曲名", "游玩状态", "皇冠", "Don Note 档位")


def read_rows():
    path = RECORDS.joinpath("9-10-star-progress.csv")
    if not path.exists():
        raise FileNotFoundError(f"找不到 {path}")
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        fields = set(reader.fieldnames or ())
        missing = [col for col in REQUIRED_CSV_COLUMNS if col not in fields]
        if missing:
            raise ValueError(f"{path.name} 缺少必需列：{missing}")
        rows = list(reader)
    if not rows:
        raise ValueError(f"{path.name} 没有数据行")
    return rows


def summarize(rows):
    stats = {}
    for row in rows:
        star = cell(row, "星级")
        if not star:
            warn(f"星级为空，已跳过：{cell(row, '曲名')}")
            continue
        stats.setdefault(star, {key: 0 for key in BUCKETS})[classify(row)] += 1
    if not stats:
        raise ValueError("9-10-star-progress.csv 没有可用的星级记录")
    return stats


# --------------------------------------------------------------------------
# 看板一：Rating V2 成长曲线 + 六维能力雷达
# --------------------------------------------------------------------------

def build_rating(history):
    snaps = history.get("snapshots") or []
    if not snaps:
        raise ValueError("snapshots 为空，无法生成 Rating 看板")
    first, last = snaps[0], snaps[-1]
    width, height = 1200, 690
    body, glow, texts, under = [], [], [], [divider(width)]
    head = svg_head(
        width, height,
        f"Rating V2 能力与成长 {first['date']} 至 {last['date']}",
        "左为太鼓鼓面造型的六维能力雷达图，青蓝虚线为最早快照，朱红实线为最新快照；"
        "右为 Rating V2 总分与前 20 末位走势。",
    )
    texts.append(text(TITLE_X, 66, "Rating V2 能力与成长", 24, INK, 600))
    texts.append(text(width - 48, 66, f"{first['date']} 至 {last['date']}", 14, DIM, 400, "end"))

    # ---- 鼓面雷达 ----------------------------------------------------------
    # 鼓心偏右 40px：左侧插画（提灯、樱花）最右延伸到 x≈103，
    # 留出余量后六维标签才不会被插画压到。
    cx, cy = 380, 362
    r_drum, r_max, r_label = 168, 136, 188
    # 鼓缘反光只画外缘的两段弧，让鼓面刻度维持原来的对比度。
    for start, end, color in ((-54, 28, DON), (126, 186, KA)):
        ax, ay = (cx + r_drum * math.cos(math.radians(start)),
                  cy + r_drum * math.sin(math.radians(start)))
        bx, by = (cx + r_drum * math.cos(math.radians(end)),
                  cy + r_drum * math.sin(math.radians(end)))
        under.append(f'<path d="M{ax:.1f} {ay:.1f} A{r_drum} {r_drum} 0 0 1 {bx:.1f} {by:.1f}" '
                     f'fill="none" stroke="{color}" stroke-opacity=".63" '
                     'stroke-width="2.6" stroke-linecap="round"/>')

    # 量程自适应：数据越过默认量程时向外扩，不做截断。
    dim_values = [snap["dims"][d] for snap in snaps for d in DIMS]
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
        body.append(f'<circle cx="{cx}" cy="{cy}" r="{radius_of(ring):.1f}" '
                    f'fill="none" stroke="{HAIRLINE}"/>')
    for i in range(6):
        px, py = polar(r_max, i)
        body.append(f'<line x1="{cx}" y1="{cy}" x2="{px:.1f}" y2="{py:.1f}" stroke="{SPOKE}"/>')

    # 刻度标在 60° 方位（爆发力与精度力两条轴之间），这条方位上多边形离外圈最远，
    # 刻度能避开轴线、顶点与标签。文字向圆心内收 7px，不压住环线。
    tick_angle = math.radians(60)
    stride = 1 if len(rings) <= 6 else 2
    for index, ring in enumerate(rings):
        if index % stride:
            continue
        inset = radius_of(ring) - 7
        texts.append(text(cx + inset * math.cos(tick_angle),
                          cy + inset * math.sin(tick_angle) + 3.5,
                          num(ring, 0), 11, DIM, 400, "middle"))

    def polygon(snapshot):
        return " ".join(
            f"{polar(radius_of(snapshot['dims'][d]), i)[0]:.1f},"
            f"{polar(radius_of(snapshot['dims'][d]), i)[1]:.1f}"
            for i, d in enumerate(DIMS)
        )

    glow.append(f'<polygon points="{polygon(first)}" fill="none" stroke="{KA}" '
                f'stroke-width="2" stroke-dasharray="6 5" stroke-linejoin="round"/>')
    body.append(f'<polygon points="{polygon(last)}" fill="{DON}" fill-opacity="0.18"/>')
    glow.append(f'<polygon points="{polygon(last)}" fill="none" stroke="{DON}" '
                f'stroke-width="2.4" stroke-linejoin="round"/>')

    # 六维标签：名称一行，数值与涨幅一行。顶部向上排，底部向下排，两侧贴外侧。
    for i, d in enumerate(DIMS):
        value = last["dims"][d]
        delta = signed(value - first["dims"][d])
        lx, ly = polar(r_label, i)
        px, py = polar(radius_of(value), i)
        glow.append(f'<circle cx="{px:.1f}" cy="{py:.1f}" r="4.4" fill="{DON}"/>')
        if i == 0:
            texts.append(text(lx, ly - 30, d, 14, DIM, 400, "middle"))
            texts.append(text(lx, ly - 8, num(value), 22, INK, 600, "middle"))
            texts.append(text(lx, ly + 12, delta, 12, DON, 400, "middle"))
        elif i == 3:
            texts.append(text(lx, ly + 22, d, 14, DIM, 400, "middle"))
            texts.append(text(lx, ly + 46, num(value), 22, INK, 600, "middle"))
            texts.append(text(lx, ly + 62, delta, 12, DON, 400, "middle"))
        else:
            anchor = "start" if i in (1, 2) else "end"
            tx = lx + 10 if anchor == "start" else lx - 10
            texts.append(text(tx, ly - 6, d, 14, DIM, 400, anchor))
            texts.append(text(tx, ly + 18, num(value), 22, INK, 600, anchor))
            texts.append(text(tx, ly + 36, delta, 12, DON, 400, anchor))

    # 图例与刻度说明
    glow.append(f'<line x1="247" y1="640" x2="273" y2="640" stroke="{KA}" '
                f'stroke-width="2" stroke-dasharray="6 5"/>')
    texts.append(text(279, 644, first["date"], 12, DIM))
    glow.append(f'<line x1="387" y1="640" x2="413" y2="640" stroke="{DON}" stroke-width="2.4"/>')
    texts.append(text(419, 644, f"{last['date']} 最新", 12, DIM))
    texts.append(text(cx, 666,
                      "环线 " + " / ".join(num(r, 0) for r in rings) + f"，圆心 {num(radar_min, 1)}",
                      11, DIM, 400, "middle"))

    # ---- 右侧指标 ----------------------------------------------------------
    floor_first, floor_last = first.get("top20_floor"), last.get("top20_floor")
    if floor_first is None or floor_last is None:
        floor_sub = "—"
    else:
        floor_sub = signed(floor_last - floor_first) + f" 较 {short_date(first['date'])}"
    col_x, cell_w = 690, 154
    kpis = [
        ("Rating V2 总分", num(last["rating"]),
         signed(last["rating"] - first["rating"]) + f" 较 {short_date(first['date'])}", 44, DON),
        ("前 20 末位", num(floor_last) if floor_last is not None else "—", floor_sub, 44, GOLD),
        ("段位", last.get("dan") or first.get("dan") or "—",
         f"记录于 {short_date(first['date'])}", 34, DIM),
    ]
    for index, (label, value, sub, size, tint) in enumerate(kpis):
        x = col_x + index * cell_w
        if index:
            body.append(f'<line x1="{x - 12}" y1="140" x2="{x - 12}" y2="232" stroke="{HAIRLINE}"/>')
        texts.append(text(x, 152, label, 13, DIM))
        texts.append(text(x, 204, value, size, INK, 600))
        texts.append(text(x, 228, sub, 12, tint))

    # ---- 走势折线 ----------------------------------------------------------
    texts.append(text(772, 276, "总分与前 20 末位走势", 14, INK, 600))
    glow.append(f'<line x1="1010" y1="272" x2="1030" y2="272" stroke="{DON}" stroke-width="2.4"/>')
    texts.append(text(1062, 276, "总分", 12, DIM, 400, "end"))
    glow.append(f'<line x1="1080" y1="272" x2="1100" y2="272" stroke="{GOLD}" stroke-width="2"/>')
    texts.append(text(1152, 276, "末位", 12, DIM, 400, "end"))

    px0, px1, py0, py1 = 772, 1140, 300, 540
    series = [snap["rating"] for snap in snaps]
    series += [snap["top20_floor"] for snap in snaps if snap.get("top20_floor") is not None]
    lo, hi = min(series), max(series)
    pad = max(0.05, (hi - lo) * 0.3)
    v_lo, v_hi = lo - pad, hi + pad
    ticks, decimals = axis_ticks(v_lo, v_hi)

    def x_of(index):
        if len(snaps) == 1:
            return (px0 + px1) / 2
        return px0 + index * (px1 - px0) / (len(snaps) - 1)

    def y_of(value):
        return py1 - (value - v_lo) / (v_hi - v_lo) * (py1 - py0)

    for tick in ticks:
        ty = y_of(tick)
        body.append(f'<line x1="{px0}" y1="{ty:.1f}" x2="{px1}" y2="{ty:.1f}" stroke="{HAIRLINE}"/>')
        texts.append(text(px0 - 14, ty + 4, num(tick, decimals), 11, DIM, 400, "end"))

    # 末位缺记录时折线只连接有值的点，缺口如实留空。
    floor_pts = [(x_of(i), y_of(s["top20_floor"])) for i, s in enumerate(snaps)
                 if s.get("top20_floor") is not None]
    if len(floor_pts) > 1:
        glow.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in floor_pts) +
                    f'" fill="none" stroke="{GOLD}" stroke-width="2" stroke-linejoin="round"/>')
    rating_pts = [(x_of(i), y_of(s["rating"])) for i, s in enumerate(snaps)]
    if len(rating_pts) > 1:
        glow.append('<polyline points="' + " ".join(f"{x:.1f},{y:.1f}" for x, y in rating_pts) +
                    f'" fill="none" stroke="{DON}" stroke-width="2.4" stroke-linejoin="round"/>')

    label_step = 1 if len(snaps) <= 1 else max(1, math.ceil(48 * (len(snaps) - 1) / (px1 - px0)))
    for i, snap in enumerate(snaps):
        x = x_of(i)
        anchor = "start" if i == 0 else "end" if i == len(snaps) - 1 else "middle"
        show_label = (i == 0) or (i == len(snaps) - 1) or (
            i % label_step == 0 and (len(snaps) - 1 - i) >= label_step / 2)
        ry = y_of(snap["rating"])
        glow.append(f'<circle cx="{x:.1f}" cy="{ry:.1f}" r="4" fill="{DON}"/>')
        if show_label:
            texts.append(text(x, ry - 12, num(snap["rating"]), 12, INK, 600, anchor))
        if snap.get("top20_floor") is not None:
            fy = y_of(snap["top20_floor"])
            glow.append(f'<circle cx="{x:.1f}" cy="{fy:.1f}" r="3.4" fill="{GOLD}"/>')
            if show_label:
                texts.append(text(x, fy + 20, num(snap["top20_floor"]), 12, DIM, 400, anchor))
        if show_label:
            texts.append(text(x, 564, short_date(snap["date"]), 11, DIM, 400, "middle"))

    texts.append(seal(48, 658))
    texts.append(text(width - 48, 666,
                      f"共 {len(snaps)} 个快照，数值取自 README 各日 Rating V2 表",
                      11, DIM, 400, "end"))

    drum_px = 2 * r_drum * DRUM_CANVAS / DRUM_OUTER
    art = [
        title_art(),
        optional_art("sakura-branch.png", 7, 419, 132, 82.5, "opacity:.84"),
        f'<img src="art/drum-face.png" style="left:{cx - drum_px / 2:.1f}px;'
        f'top:{cy - drum_px / 2:.1f}px;width:{drum_px:.1f}px;height:{drum_px:.1f}px">',
    ]
    return {
        "name": "rating-dashboard",
        "width": width, "height": height,
        "bg": ("rating-bg.jpg", 1200, 690),
        "panels": [(672, 132, 488, 108), (706, 254, 454, 330)],
        "art": art,
        "svg": finish(head, under, body, glow, texts),
    }


# --------------------------------------------------------------------------
# 看板二：★9 / ★10 谱面进度点阵
# --------------------------------------------------------------------------

def build_progress(stats):
    width, height = 1200, 440
    cols = 105
    pitch = (width - 96) / cols
    dot_r = 3.6
    x0 = 48
    # 标签字数不同，数值紧跟标签而不是对齐成松散的一列。
    value_offset = {"虹冠": 56, "金冠": 56, "银冠": 56, "无冠": 56,
                    "已玩未通关": 95, "未游玩": 68}

    def dot(cx, cy, key, radius=dot_r):
        if key == "已玩未通关":
            return (f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius - 0.6:.1f}" fill="none" '
                    f'stroke="{KA}" stroke-width="1.4"/>')
        return f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" fill="{FILLS[key]}"/>'

    total = sum(sum(b.values()) for b in stats.values())
    head = svg_head(
        width, height,
        "国服魔王 ★9–★10 谱面进度",
        f"共 {total} 张谱面，每张一个圆点：浅紫为虹冠，鎏金为金冠，银色为银冠，灰银为已通关无冠，"
        "青蓝空心为已玩未通关，深色为未游玩。",
    )
    body, glow, texts = [], [divider(width)], []
    texts.append(text(TITLE_X, 66, "国服魔王 ★9–★10 谱面进度", 24, INK, 600))
    texts.append(text(width - 48, 66, f"共 {total} 张谱面，每点一张", 14, DIM, 400, "end"))

    band_y = 164
    for star in sorted(stats, key=lambda s: (len(s), s)):
        bucket = stats[star]
        count = sum(bucket.values())
        cleared = sum(bucket[key] for key in CLEARED_BUCKETS)
        right = x0 + cols * pitch - dot_r

        texts.append(text(x0, band_y, f"★{star}", 26, INK, 600))
        texts.append(text(x0 + 62, band_y, f"{count} 张谱面", 14, DIM))
        texts.append(text(right, band_y, f"{cleared} / {count}", 20, INK, 600, "end"))
        if cleared == count:
            glow.append(text(right, band_y + 26, "已通关全部谱面", 13, GOLD, 400, "end"))
            if star == "9":
                texts.append(completion_seal(width - 220, band_y - 22))
        else:
            texts.append(text(right, band_y + 26, f"还剩 {count - cleared} 张未通关", 13, DIM, 400, "end"))

        for slot, key in enumerate(BUCKETS):
            lx = x0 + slot * 145
            body.append(dot(lx + 5, band_y + 22, key, 4))
            texts.append(text(lx + 18, band_y + 26, key, 13, DIM))
            texts.append(text(lx + value_offset[key], band_y + 26, str(bucket[key]), 14, INK, 600))

        top = band_y + 48
        drawn = 0
        for key in BUCKETS:
            for _ in range(bucket[key]):
                body.append(dot(x0 + dot_r + (drawn % cols) * pitch,
                                top + (drawn // cols) * pitch, key))
                drawn += 1

        band_y = top + math.ceil(count / cols) * pitch + 44

    texts.append(seal(48, 412))
    texts.append(text(width - 48, 428, "统计自 records/9-10-star-progress.csv", 11, DIM, 400, "end"))
    return {
        "name": "progress-dashboard",
        "width": width, "height": height,
        "bg": ("progress-bg.jpg", 1200, 470),
        "panels": [(32, 138, 1136, 116), (32, 262, 1136, 116)],
        "art": [title_art()],
        "svg": finish(head, [], body, glow, texts),
    }


# --------------------------------------------------------------------------
# 看板三：王牌 Top 20 单曲榜
# --------------------------------------------------------------------------

def build_top20(data):
    entries = [e for e in (data.get("entries") or []) if isinstance(e.get("rating"), (int, float))]
    if not entries:
        raise ValueError("top20-rating.json 没有可用的 entries")
    entries.sort(key=lambda e: e["rating"], reverse=True)
    width, height = 1200, 650
    col_w, col_xs = 530, (48, 622)
    bar_x, bar_w = 390, 80
    text_w = bar_x - 58 - 8

    ratings = [e["rating"] for e in entries]
    axis_lo = min(8.0, float(math.floor(min(ratings))))
    axis_hi = max(9.5, float(math.ceil(max(ratings))))

    head = svg_head(
        width, height,
        f"Rating V2 王牌单曲榜 {data.get('date', '')}",
        f"按单曲 Rating 降序的前 {len(entries)} 张谱面，左列第 1–10 名，右列第 11–20 名。",
    )
    body, glow, texts = [], [divider(width)], []
    body.append('<defs><linearGradient id="foil">'
                '<stop offset="0" stop-color="#E8A639" stop-opacity=".25"/>'
                '<stop offset=".34" stop-color="#FFE3A0" stop-opacity=".15"/>'
                '<stop offset=".78" stop-color="#6D451B" stop-opacity=".13"/>'
                '<stop offset="1" stop-color="#E8A639" stop-opacity=".18"/>'
                '</linearGradient></defs>')
    texts.append(text(TITLE_X, 66, "Rating V2 王牌单曲榜", 24, INK, 600))
    texts.append(text(width - 48, 66,
                      f"{data.get('date', '')} · 总分 {num(data['overall'])} · 前 20 末位 {num(data['floor'])}",
                      14, DIM, 400, "end"))

    body.append(f'<line x1="600" y1="140" x2="600" y2="600" stroke="{HAIRLINE}"/>')
    for label, col_x in zip(("第 1 – 10 名", "第 11 – 20 名"), col_xs):
        texts.append(text(col_x, 152, label, 13, DIM))

    for column, col_x in enumerate(col_xs):
        chunk = entries[column * 10:(column + 1) * 10]
        accent = DON if column == 0 else KA
        for row, entry in enumerate(chunk):
            y = 186 + row * 44
            rank = entry.get("rank", column * 10 + row + 1)
            if rank == 1:
                body.append(f'<rect x="{col_x - 8}" y="{y - 26}" width="{col_w + 8}" height="47" rx="8" '
                            f'fill="url(#foil)" stroke="{GOLD}" stroke-opacity="0.64"/>')
                body.append(f'<path d="M{col_x - 3} {y - 19} h11 v26 l-5.5 -4 -5.5 4 Z" '
                            'fill="#E1AB50"/>')
                glow.append(f'<path d="M{col_x + 14} {y - 26} h150" stroke="#FFE3A0" '
                            'stroke-width="1.2" stroke-opacity=".8" stroke-linecap="round"/>')
            rank_fill = GOLD if rank == 1 else INK if rank <= 3 else DIM
            texts.append(text(col_x + 30, y, str(rank), 20, rank_fill, 600, "end"))

            crown = cell(entry, "crown")
            if crown in CROWN_BUCKETS:
                body.append(crown_icon(col_x + 44, y - 6, 0.7, FILLS[CROWN_BUCKETS[crown]]))

            title = clip(str(entry.get("title", "")), text_w, 15)
            texts.append(text(col_x + 58, y, title, 15, INK, 600))
            acc = entry.get("acc")
            acc_part = f" · 准度 {num(acc)}%" if isinstance(acc, (int, float)) else ""
            meta = (f"★{entry.get('stars', '?')} {entry.get('face', '')}{acc_part}"
                    f" · 良 {entry.get('good', '?')} / 可 {entry.get('ok', '?')} / 不可 {entry.get('ng', '?')}")
            texts.append(text(col_x + 58, y + 16, clip(meta, text_w, 11), 11, DIM))

            ratio = (entry["rating"] - axis_lo) / (axis_hi - axis_lo)
            fill_w = max(4.0, bar_w * min(1.0, max(0.0, ratio)))
            body.append(f'<rect x="{col_x + bar_x}" y="{y - 10}" width="{bar_w}" height="6" rx="3" '
                        f'fill="{TRACK}"/>')
            bar = (f'<rect x="{col_x + bar_x}" y="{y - 10}" width="{fill_w:.1f}" height="6" rx="3" '
                   f'fill="{GOLD if rank == 1 else accent}"/>')
            (glow if rank == 1 else body).append(bar)
            texts.append(text(col_x + col_w, y, num(entry["rating"]), 20, INK, 600, "end"))

    texts.append(seal(48, 622))
    texts.append(text(width - 48, 638,
                      f"Rating 条量程 {num(axis_lo, 1)} – {num(axis_hi, 1)} · "
                      "数据取自 records/top20-rating.json",
                      11, DIM, 400, "end"))
    return {
        "name": "top20-dashboard",
        "width": width, "height": height,
        "bg": ("top20-bg.jpg", 1200, 664),
        "panels": [(32, 136, 556, 476), (606, 136, 562, 476)],
        "art": [title_art()],
        "svg": finish(head, [], body, glow, texts),
    }


# --------------------------------------------------------------------------
# 看板四：★10 难度分档阶梯
# --------------------------------------------------------------------------

def build_tiers(rows):
    tiers = {}
    for row in rows:
        if cell(row, "星级") != "10":
            continue
        key = cell(row, "Don Note 档位") or "未分类"
        tiers.setdefault(key, {k: 0 for k in BUCKETS})
        tiers[key][classify(row)] += 1
    if not tiers:
        raise ValueError("9-10-star-progress.csv 没有 ★10 记录")

    order = [t for t in TIER_ORDER if t in tiers] + [t for t in tiers if t not in TIER_ORDER]
    total = sum(sum(tiers[t].values()) for t in order)
    width, height = 1200, 640
    bar_x, bar_max = 166, 770
    widest = max(sum(tiers[t].values()) for t in order)
    pitch, top = 20, 172

    head = svg_head(
        width, height,
        "★10 难度分档通关阶梯",
        f"★10 共 {total} 张谱面，按 Don Note 难度档位从难到易排列，"
        "每档一条分段条：浅紫为虹冠，鎏金为金冠，银色为银冠，灰银为无冠，青色为已玩未通关，深色为未游玩。",
    )
    body, glow, texts = [], [divider(width)], []
    texts.append(text(TITLE_X, 66, "★10 难度分档通关阶梯", 24, INK, 600))
    texts.append(text(width - 48, 66, f"共 {total} 张谱面 · {len(order)} 个档位", 14, DIM, 400, "end"))

    texts.append(text(152, 152, "档位", 12, DIM, 400, "end"))
    texts.append(text(bar_x, 152, "谱面数与构成", 12, DIM))
    texts.append(text(1060, 152, "通关", 12, DIM, 400, "end"))
    texts.append(text(1152, 152, "通关率", 12, DIM, 400, "end"))
    body.append(f'<line x1="1010" y1="140" x2="1010" y2="{top + len(order) * pitch - 9}" '
                f'stroke="{HAIRLINE}"/>')

    for index, tier in enumerate(order):
        bucket = tiers[tier]
        count = sum(bucket.values())
        cleared = sum(bucket[key] for key in CLEARED_BUCKETS)
        y = top + index * pitch
        tint = GOLD if tier == "SS" else DIM if tier == "未分类" else INK
        texts.append(text(152, y + 4, tier, 13, tint, 600, "end"))

        width_total = bar_max * count / widest
        offset = bar_x
        for key in BUCKETS:
            if not bucket[key]:
                continue
            segment = width_total * bucket[key] / count
            color = KA_DIM if key == "已玩未通关" else FILLS[key]
            body.append(f'<rect x="{offset:.1f}" y="{y - 5}" width="{max(segment, 1.0):.1f}" '
                        f'height="10" fill="{color}"/>')
            offset += segment
        texts.append(text(1060, y + 4, f"{cleared}/{count}", 12, DIM, 400, "end"))
        rate = cleared / count * 100
        texts.append(text(1152, y + 4, f"{rate:.0f}%", 13,
                          GOLD if cleared == count else INK, 600, "end"))

    legend_y = top + len(order) * pitch + 26
    for slot, key in enumerate(BUCKETS):
        lx = 48 + slot * 140
        color = KA_DIM if key == "已玩未通关" else FILLS[key]
        body.append(f'<rect x="{lx}" y="{legend_y - 9}" width="14" height="10" fill="{color}"/>')
        texts.append(text(lx + 22, legend_y, key, 13, DIM))

    texts.append(seal(48, 606))
    texts.append(text(width - 48, 622,
                      "统计自 records/9-10-star-progress.csv 的「Don Note 档位」列",
                      11, DIM, 400, "end"))
    return {
        "name": "tiers-dashboard",
        "width": width, "height": height,
        "bg": ("tiers-bg.jpg", 1200, 664),
        "panels": [(32, 136, 1136, 414), (32, 558, 800, 40), (1018, 136, 150, 414)],
        "art": [title_art(), optional_art("torii.png", 936, 545, 99.2, 62, "opacity:.52")],
        "svg": finish(head, [], body, glow, texts),
    }


# --------------------------------------------------------------------------
# 看板五：最新出勤快报 + 金冠荣誉墙
# --------------------------------------------------------------------------

def build_crowns(history, rows):
    session = (history["snapshots"][-1].get("session") or {})
    crowns = [row for row in rows if cell(row, "皇冠") in ("金", "虹")]
    crowns.sort(key=lambda r: (cell(r, "星级") != "10", cell(r, "星级"), cell(r, "皇冠") != "虹"))
    rainbow = sum(1 for row in crowns if cell(row, "皇冠") == "虹")
    caption = f"金冠 {len(crowns) - rainbow} 张"
    if rainbow:
        caption += f" · 虹冠 {rainbow} 张"
    wall_title = "金冠与虹冠荣誉墙" if rainbow else "金冠荣誉墙"

    # 三列可放下本期最长的中文曲名，第二行留给谱面和实分。
    cols = 3
    cell_w = 1104 / cols
    cell_h = 52
    rows_n = math.ceil(len(crowns) / cols) if crowns else 0

    wall_label_y = 150
    panels = []
    milestones = session.get("milestones") or []
    if session:
        extra = max(0, len(milestones) - 2) * 24
        height = 350 + rows_n * cell_h + extra
    else:
        height = 150 + rows_n * cell_h + 70
    width = 1200

    head = svg_head(
        width, height,
        f"最新出勤与{wall_title}",
        f"最新出勤与荣誉墙：{caption}。" if session else f"荣誉墙：{caption}。",
    )
    body, glow, texts, art = [], [divider(width)], [], [title_art()]
    texts.append(text(TITLE_X, 66, f"最新出勤与{wall_title}" if session else wall_title,
                      24, INK, 600))
    stamp = session.get("date") or history["snapshots"][-1]["date"]
    texts.append(text(width - 48, 66, f"{stamp} · {caption}", 14, DIM, 400, "end"))

    if session:
        stats = [("游玩局数", "plays"), ("涉及谱面", "charts"),
                 ("新增成绩", "new_charts"), ("新增通关", "new_clears"), ("刷新最高分", "improved")]
        shown = [(label, session[key]) for label, key in stats
                 if isinstance(session.get(key), (int, float))]
        for slot, (label, value) in enumerate(shown):
            x = 48 + slot * 112
            texts.append(text(x, 176, label, 14, DIM))
            texts.append(text(x, 212, str(int(value)), 26, INK, 600))
        panels.append((32, 136, 1136, 108 + extra))
        body.append(f'<line x1="612" y1="150" x2="612" y2="{236 + extra}" stroke="{HAIRLINE}"/>')
        art.append('<img src="art/lantern.png" style="left:634px;top:142px;width:30px;height:45px">')
        texts.append(text(672, 168, "里程碑", 12, DIM))
        for slot, item in enumerate(milestones):
            y = 200 + slot * 24
            glow.append(crown_icon(680, y - 5, 0.62))
            texts.append(text(696, y, clip(str(item), 440, 14), 14, GOLD, 600))
        wall_label_y = 290 + extra
        ribbon_y = 262 + extra
        ribbon = optional_art("mizuhiki.png", 458, ribbon_y - 13, 284, 26.625, "opacity:.92")
        art.append(ribbon)
        for x0, x1, color in ((332, 478, DON), (722, 868, GOLD)):
            body.append(f'<path d="M{x0} {ribbon_y} H{x1}" stroke="{color}" stroke-opacity=".38"/>')
        if not ribbon:
            body.append(f'<path d="M478 {ribbon_y} H590 l10 -6 10 6 -10 6 -10 -6 M610 {ribbon_y} H722" '
                        f'fill="none" stroke="{GOLD}" stroke-opacity=".56"/>')
        for x, dy, size in ((354, -7, 1.3), (395, 8, 1.6), (435, -5, 2.6),
                            (764, 6, 2.6), (809, -7, 1.6), (848, 7, 1.3)):
            y = ribbon_y + dy
            glow.append(f'<path d="M{x} {y - size} l{size} {size} -{size} {size} -{size} -{size} Z" '
                        f'fill="{GOLD}" fill-opacity=".65"/>')

    texts.append(text(48, wall_label_y, wall_title, 18, INK, 600))
    ten = sum(1 for r in crowns if cell(r, "星级") == "10")
    texts.append(text(48 + 18 * len(wall_title) + 16, wall_label_y,
                      f"★10 {ten} 张 · ★9 {len(crowns) - ten} 张", 13, DIM))

    grid_top = wall_label_y + 30
    for index, row in enumerate(crowns):
        col, line = index % cols, index // cols
        x = 48 + col * cell_w
        y = grid_top + line * cell_h
        is_ten = cell(row, "星级") == "10"
        is_rainbow = cell(row, "皇冠") == "虹"
        color = RAINBOW if is_rainbow else GOLD
        if is_ten or is_rainbow:
            body.append(f'<rect x="{x:.1f}" y="{y - 24}" width="{cell_w - 10:.1f}" height="46" rx="8" '
                        f'fill="{color}" fill-opacity="0.10" stroke="{color}" stroke-opacity="0.5"/>')
        (glow if is_ten or is_rainbow else body).append(crown_icon(x + 14, y - 8, 0.8, color))
        title = clip(cell(row, "曲名"), cell_w - 52, 15)
        texts.append(text(x + 30, y - 2, title, 15, color if is_ten or is_rainbow else INK, 600))
        info = f"★{cell(row, '星级')} {cell(row, '谱面')}"
        score = cell(row, "菌菌查到的机台最高分")
        if score:
            info += f"  ·  {int(score):,} 分"
        texts.append(text(x + 30, y + 16, info, 12, DIM))

    footer_y = grid_top + rows_n * cell_h + 30
    texts.append(seal(48, height - 32))
    texts.append(text(width - 48, min(footer_y, height - 18),
                      "统计自 records/9-10-star-progress.csv", 11, DIM, 400, "end"))

    panels.append((32, wall_label_y + 2, 1136, rows_n * cell_h + 20))
    return {
        "name": "crowns-dashboard",
        "width": width, "height": height,
        "bg": ("crowns-bg.jpg", 1200, 768),
        "panels": panels,
        "art": art,
        "svg": finish(head, [], body, glow, texts),
    }


# --------------------------------------------------------------------------

def main():
    from render_png import render_html_to_png

    history = load_history()
    rows = read_rows()
    stats = summarize(rows)
    ASSETS.mkdir(exist_ok=True)

    cards = [
        build_rating(history),
        build_progress(stats),
        build_tiers(rows),
        build_crowns(history, rows),
    ]

    top20_path = RECORDS.joinpath("top20-rating.json")
    if top20_path.exists():
        try:
            cards.insert(1, build_top20(
                json.loads(top20_path.read_text(encoding="utf-8"))))
        except (ValueError, KeyError, TypeError) as error:
            warn(f"跳过 top20-dashboard.png：{error}")
    else:
        warn("records/top20-rating.json 不存在，跳过 top20-dashboard.png")

    for card in cards:
        missing = [name for name in _art_refs(card) if not (ART / name).is_file()]
        if missing:
            warn(f"{card['name']} 缺少素材：{missing}")
        out = ASSETS / f"{card['name']}.png"
        render_html_to_png(compose(card), out, card["width"], card["height"], SCALE,
                           max_bytes=MAX_PNG_BYTES)
        print(f"{out.relative_to(ROOT)}  {out.stat().st_size / 1024:.0f} KB")

    for stale in ASSETS.glob("*-dashboard.svg"):
        stale.unlink()
        print(f"已删除旧版 {stale.relative_to(ROOT)}")


def _art_refs(card):
    refs = [card["bg"][0]]
    for item in card.get("art", ()):
        for token in item.split('"'):
            if token.startswith("art/"):
                refs.append(token[4:])
    return refs


if __name__ == "__main__":
    main()
