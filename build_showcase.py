#!/usr/bin/env python3
"""从本地成绩快照生成 Pages 数据和 README 的五幅动效 SVG。"""

import csv
import json
import math
import re
import sys
from collections import defaultdict
from datetime import date, datetime, timezone
from html import escape
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree

from render_dashboard import DIMS, TIER_ORDER

ROOT = Path(__file__).resolve().parent
RECORDS = ROOT / "records"
DATA_JS = ROOT / "docs" / "data.js"
SVG_DIR = ROOT / "assets" / "svg"
CROWN_STAT = {"金": "gold", "虹": "rainbow", "银": "silver", "无": "uncrownedClears"}
STATUSES = {"已通关": "cleared", "已玩未通关": "failed", "截至快照无记录": "unplayed"}
PROGRESS_TEXT = {
    "face": "谱面", "title": "曲名", "tier": "Don Note 档位", "status": "游玩状态",
    "crown": "皇冠", "author": "控制台曲目副标题／作者", "songId": "机台曲目ID",
    "judgmentSource": "判定来源", "titleNote": "曲名核对", "recordRefs": "控制台记录编号",
    "photoNewBest": "当时刷新最高",
}
PROGRESS_NUMBERS = {
    "stars": "星级", "slotRow": "档内行", "slotColumn": "档内列",
    "score": "菌菌查到的机台最高分", "good": "控制台良", "ok": "控制台可", "ng": "控制台不可",
    "photoScore": "照片实分", "recordedGood": "良", "recordedOk": "可", "recordedNg": "不可",
}


def csv_rows(path, required):
    """按列名校验 CSV，拒绝重复列、错位行或空表。"""
    with path.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = reader.fieldnames or []
        missing = set(required).difference(columns)
        if missing or len(set(columns)) != len(columns):
            raise ValueError(f"{path.name} 表头缺列或重复：{sorted(missing)}")
        rows = []
        for row in reader:
            if None in row or None in row.values():
                raise ValueError(f"{path.name} 第 {reader.line_num} 行列数异常")
            rows.append(row)
    if not rows:
        raise ValueError(f"{path.name} 没有数据")
    return rows


def optional_int(value):
    if value in ("", None):
        return None
    number = int(value)
    if number < 0:
        raise ValueError(f"成绩表数值不能为负数：{number}")
    return number


def load_progress(records):
    """按机台 ID 和表里谱关联明细；未对应曲目保留总表原貌。"""
    scores = {}
    for row in csv_rows(records / "kinoko-scores-latest.csv",
                        ("机台曲目ID", "星级", "谱面", "日文曲名", "游玩次数", "最高分时间")):
        key = (row["机台曲目ID"], row["谱面"])
        if not key[0] or key in scores:
            raise ValueError("最新机台明细中出现缺失或重复的谱面 ID")
        scores[key] = row

    # 旧版总表未收录机台曲目 ID，仍可按 Don Note 位置独立展示。
    required = (set(PROGRESS_TEXT.values()) | set(PROGRESS_NUMBERS.values())) - {"机台曲目ID"}
    progress = []
    seen_slots, seen_charts = set(), set()
    for row in csv_rows(records / "9-10-star-progress.csv", required):
        chart = {key: row.get(column) or None for key, column in PROGRESS_TEXT.items()}
        chart.update({key: optional_int(row[column]) for key, column in PROGRESS_NUMBERS.items()})
        stars, tier = chart["stars"], chart["tier"] or "未分类"
        chart["tier"] = tier
        if stars not in (9, 10) or not chart["title"] or chart["face"] not in ("表谱", "里谱"):
            raise ValueError("总表中的曲名、星级或表里谱无效")
        if chart["status"] not in STATUSES or chart["crown"] not in (*CROWN_STAT, None):
            raise ValueError(f"{chart['title']} 的游玩状态或皇冠无效")
        if chart["crown"] in ("银", "金", "虹") and chart["status"] != "已通关":
            raise ValueError(f"{chart['title']} 的皇冠和通关状态不一致")
        if not chart["slotRow"] or not chart["slotColumn"]:
            raise ValueError(f"{chart['title']} 缺少档内位置")
        slot = f"{stars}/{tier}/{chart['slotRow']}/{chart['slotColumn']}"
        key = (chart["songId"], chart["face"])
        if slot in seen_slots or (key[0] and key in seen_charts):
            raise ValueError(f"总表中出现重复谱面：{slot}")
        seen_slots.add(slot)
        seen_charts.add(key)
        detail = scores.get(key, {})
        if detail and int(detail["星级"]) != stars:
            raise ValueError(f"{chart['title']} 与机台明细的星级不符")
        chart.update(id=slot, titleJp=detail.get("日文曲名") or None,
                     plays=optional_int(detail.get("游玩次数")), bestAt=detail.get("最高分时间") or None)
        progress.append(chart)
    return progress


def counts(charts):
    """分别计入游玩状态与通关后的皇冠类型。"""
    result = dict.fromkeys(("total", "cleared", "failed", "unplayed", *CROWN_STAT.values()), 0)
    for chart in charts:
        result["total"] += 1
        result[STATUSES[chart["status"]]] += 1
        if chart["status"] == "已通关":
            result[CROWN_STAT[chart["crown"] or "无"]] += 1
    return result


def validate_history(history):
    if not history:
        raise ValueError("Rating V2 历史快照为空")
    for snap in history:
        date.fromisoformat(snap["date"])
        values = [snap["rating"], *(snap["dims"][dim] for dim in DIMS)]
        if snap.get("top20_floor") is not None:
            values.append(snap["top20_floor"])
        if any(type(v) not in (float, int) or not math.isfinite(v) or v < 0 for v in values):
            raise ValueError(f"{snap['date']} 的 Rating V2 快照数值无效")
    if len({snap["date"] for snap in history}) != len(history):
        raise ValueError("Rating V2 快照日期重复")


def load_data(records=RECORDS):
    """从同一批快照生成首页摘要、逐谱明细与分档统计。"""
    history = json.loads((records / "rating-history.json").read_text(encoding="utf-8-sig"))["snapshots"]
    validate_history(history)
    history.sort(key=lambda snap: snap["date"])
    latest = history[-1]
    board = json.loads((records / "top20-rating.json").read_text(encoding="utf-8-sig"))
    top20 = sorted(board["entries"], key=lambda entry: entry["rank"])
    if [entry["rank"] for entry in top20] != list(range(1, 21)):
        raise ValueError("Top 20 榜单名次不完整或重复")
    if (board["date"] != latest["date"] or board["overall"] != latest["rating"]
            or board["floor"] != latest.get("top20_floor") or board["floor"] != top20[-1]["rating"]):
        raise ValueError("请同步更新 Top 20 榜单与最新快照的日期、总分和入榜线")
    if any(a["rating"] < b["rating"] for a, b in zip(top20, top20[1:])):
        raise ValueError("Top 20 榜单未按单曲 Rating 降序排列")
    progress = load_progress(records)
    by_tier = defaultdict(list)
    for chart in progress:
        if chart["stars"] == 10:
            by_tier[chart["tier"]].append(chart)
    tier_order = dict.fromkeys([*TIER_ORDER, *by_tier])
    tiers = [{"tier": tier, **counts(by_tier[tier])} for tier in tier_order if tier in by_tier]
    star_counts = {str(star): counts(c for c in progress if c["stars"] == star) for star in (9, 10)}
    crowns = [c for c in progress if c["crown"] in ("金", "虹")]
    return {
        "summary": {
            "date": latest["date"], "rating": latest["rating"],
            "dan": next((s["dan"] for s in reversed(history) if s.get("dan")), None),
            "top20Floor": latest.get("top20_floor"), "stars": star_counts,
            "gold": sum(s["gold"] for s in star_counts.values()),
            "rainbow": sum(s["rainbow"] for s in star_counts.values()),
            "session": latest.get("session"),
        },
        "ratingHistory": history, "top20": top20, "progress": progress,
        "tiers": tiers, "crowns": crowns,
    }


def json_line(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


def render_js(data, path):
    """每张谱面单占一行便于审查，仅在数据变更时更新生成时间。"""
    groups = [f'  "summary":{json_line(data["summary"])}']
    for key in ("ratingHistory", "top20", "progress", "tiers", "crowns"):
        rows = ",\n".join("    " + json_line(row) for row in data[key])
        groups.append(f'  "{key}":[\n{rows}\n  ]')
    body = ",\n".join(groups) + "\n};\n"
    previous = path.read_text(encoding="utf-8") if path.exists() else ""
    prefix = 'window.TAIKO_DATA = {\n  "generatedAt":'
    stamp, _, old_body = previous.removeprefix(prefix).partition(",\n")
    valid_stamp = re.fullmatch(r'"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ"', stamp)
    if previous.startswith(prefix) and valid_stamp and old_body == body:
        return previous
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return prefix + json_line(now) + ",\n" + body


# 自包含矢量。静止时保留完整图案，仅隐藏需要运动才能成立的光迹。
DEFS = """
<linearGradient id="night" x2=".96" y2=".35" gradientUnits="objectBoundingBox">
  <stop stop-color="#101a2f"/><stop offset=".55" stop-color="#0c1324"/><stop offset="1" stop-color="#20263d"/>
</linearGradient>
<linearGradient id="metal" x2="1" y2=".3">
  <stop stop-color="#92603d"/><stop offset=".27" stop-color="#f5d393"/>
  <stop offset=".58" stop-color="#b18153"/><stop offset="1" stop-color="#e9b75b"/>
</linearGradient>
<linearGradient id="verm" x2=".86" y2=".54">
  <stop stop-color="#701e32"/><stop offset=".32" stop-color="#f67451"/>
  <stop offset=".61" stop-color="#ef474b"/><stop offset="1" stop-color="#81233a"/>
</linearGradient>
<pattern id="waves" width="48" height="24" patternUnits="userSpaceOnUse">
  <g fill="none" stroke="#718794" stroke-width=".85">
    <path d="M0 24a24 24 0 0 1 48 0M5 24a19 19 0 0 1 38 0M10 24a14 14 0 0 1 28 0M15 24a9 9 0 0 1 18 0"/>
  </g>
</pattern>
<radialGradient id="spark"><stop stop-color="#fff5c0"/><stop offset=".25" stop-color="#ffb459" stop-opacity=".54"/><stop offset="1" stop-color="#ff7c42" stop-opacity="0"/></radialGradient>
<path id="star" d="M0 -8Q1 -1 6 0Q1 1 0 8Q-1 1 -6 0Q-1 -1 0 -8" fill="#ffedb0"/>
"""
STYLE = """
text { font-family: 'Segoe UI','Microsoft YaHei','PingFang SC','Noto Sans CJK SC',sans-serif }
.serif { font-family: 'Songti SC','Noto Serif CJK SC','SimSun',serif; font-weight: 700 }
.digits { font-family: Bahnschrift,'DIN Alternate','Segoe UI','Microsoft YaHei',sans-serif; font-weight: 600 }
.sway { animation: sway 4.8s ease-in-out infinite alternate }
.petal { animation: drift 5s ease-in-out infinite alternate }
.ripple { transform-box:fill-box; transform-origin:center; animation:ripple 3.2s ease-out infinite }
.march { animation: march 4s linear infinite }
.glint { animation: glint 5s ease-in-out infinite alternate }
.glitter { animation: twinkle 3.4s ease-in-out infinite }
@keyframes sway { from { transform:rotate(-3deg) } to { transform:rotate(3deg) } }
@keyframes drift { from { transform:translate(-3px,-9px) rotate(-14deg) } to { transform:translate(9px,8px) rotate(18deg) } }
@keyframes ripple { 0% { transform:scale(.83);opacity:.75 } 85%,100% {transform:scale(1.15);opacity:0} }
@keyframes march { to { transform:translateX(80px) } }
@keyframes glint { from {stroke-dashoffset: 0} to {stroke-dashoffset: -220} }
@keyframes twinkle {
  0%,100% {opacity:.2;transform:translateY(6px) scale(.52)}
  42% {opacity:1;transform:translateY(-5px) scale(1.15)}
  76% {opacity:.38;transform:translateY(-9px) scale(.7)}
}
@media (prefers-reduced-motion: reduce) {
  * { animation:none !important }
  .motion-only { display:none }
}
"""


HANABI = """
<style>
.launch,.bloom,.shower { animation: ascend 5.6s ease-out var(--start) infinite }
.bloom { animation-name: bloom }
.shower { animation-name: shower }
@keyframes ascend {
  0%,100% {transform:translateY(var(--rise));opacity:0}
  5%,15% {opacity:1}
  19%,99% {transform:translateY(0);opacity:0}
}
@keyframes bloom {
  0%,16% {transform:scale(.06);opacity:0}
  22% {opacity:1}
  34% {transform:scale(.96);opacity:.95}
  61%,100% {transform:translateY(9px) scale(1.08);opacity:0}
}
@keyframes shower {
  0%,19% {transform:scale(.2);opacity:0}
  31% {transform:scale(.89);opacity:1}
  53% {opacity:.8}
  74%,100% {transform:translateY(17px) scale(1.08);opacity:0}
}
</style>
<linearGradient id="trail" x2="0" y2="1">
  <stop stop-color="#fff9ca"/><stop offset="1" stop-color="#ff8546" stop-opacity="0"/>
</linearGradient>
"""


def stardust(x, y, width, height, count):
    """按固定间隔错开金粉与星芒，重复构建时位置相同。"""
    stars = []
    for i in range(count):
        px = x + (i * 73 + 13) % width
        py = y + (i * 43 + 7) % height
        shape = ('<circle r="12" fill="url(#spark)"/><use href="#star"/>'
                 if i % 4 == 0 else '<circle r="1.7" fill="#ffd688"/>')
        stars.append(f'<g transform="translate({px} {py})"><g class="glitter" '
                     f'style="animation-delay:-{i * 1.37 % 3.4:.2f}s">{shape}</g></g>')
    return "".join(stars)


def plate(height, title, description, body, defs=""):
    """统一夜漆底、细嵌金边和无障碍图名。"""
    return f'''<svg xmlns="http://www.w3.org/2000/svg" width="1200" height="{height}" viewBox="0 0 1200 {height}"
  role="img" aria-labelledby="title desc">
<title id="title">{escape(title)}</title><desc id="desc">{escape(description)}</desc>
<defs>{DEFS}{defs}</defs>
<style>{STYLE}</style>
<rect width="1200" height="{height}" rx="12" fill="url(#night)"/>
<rect x="1.5" y="1.5" width="1197" height="{height - 3}" rx="11" fill="none" stroke="#ac8859" stroke-opacity=".65"/>
{body}
</svg>
'''


def label(x, y, value, size, color="#f8edda", *, style="", anchor="start", klass=""):
    return (f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" text-anchor="{anchor}"'
            f' class="{klass}" style="{style}">{escape(str(value))}</text>')


def drum():
    """椭圆鼓面、三巴纹、铆钉、交错的绳索与渐变漆木鼓身。"""
    studs = []
    for i in range(30):
        angle = i * math.tau / 30
        x, y = -24 + 82 * math.cos(angle), 85 * math.sin(angle)
        studs.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="2.3" fill="#4a3632"/>')
    tomoe = "".join(f'<path transform="rotate({a})" d="M0 -31C19 -34 33 -18 32 -1'
                    'C28 -13 17 -19 10 -15C8 -9 2 -7 -4 -10C-14 -15 -11 -28 0 -31Z"/>'
                    for a in (0, 120, 240))
    return f'''
<g transform="translate(960 181) rotate(-16)">
  <ellipse cx="32" cy="8" rx="91" ry="96" fill="#342032" stroke="#c79568" stroke-width="4"/>
  <path d="M-24 -94C-3 -100 20 -94 40 -88C85 -76 121 -42 123 5C126 52 92 89 45 103L-23 94Z"
        fill="url(#verm)" stroke="#422030" stroke-width="3"/>
  <g fill="none" stroke-linecap="round">
    <path d="M31 -87Q87 -68 108 -30M55 -63Q111 -31 119 -2M62 -39Q110 -10 121 18M62 28Q97 48 106 64M43 70Q62 86 70 94"
          stroke="#781c2e" stroke-width="3"/>
    <path d="M47 -77L58 -39L99 -53L68 -9L121 -1L65 24L109 62L48 58L74 92L5 85"
          stroke="#62283b" stroke-width="7"/>
    <path d="M47 -77L58 -39L99 -53L68 -9L121 -1L65 24L109 62L48 58L74 92L5 85"
          stroke="url(#metal)" stroke-width="3"/>
  </g>
  <ellipse cx="-24" rx="91" ry="95" fill="#3b303a" stroke="#e8bc84" stroke-width="4"/>
  <ellipse cx="-24" rx="86" ry="90" fill="url(#skin)" stroke="#aa7950" stroke-width="2"/>
  <ellipse cx="-24" rx="73" ry="77" fill="none" stroke="#be9b73" stroke-width="1.4"/>
  {''.join(studs)}
  <g transform="translate(-24 0) scale(1.35)" fill="#aa373b">{tomoe}</g>
  <g fill="none" stroke-width="3.5">
    <ellipse class="echo" cx="-24" rx="65" ry="68" stroke="#fff8d1"/>
    <ellipse class="echo" cx="-24" rx="65" ry="68" stroke="#fff8d1" style="animation-delay:-1.6s"/>
  </g>
</g>
<g stroke-linejoin="round" stroke="#9d734f" stroke-width="2">
  <path class="bachi" style="transform-origin:1026px 22px" d="M965 97L1021 20Q1024 16 1029 19Q1032 22 1029 26L972 103Q968 108 965 104Q962 102 965 97Z" fill="url(#metal)"/>
  <path class="bachi" style="transform-origin:1098px 55px;animation-delay:-1.6s" d="M983 113L1094 51Q1099 48 1102 53Q1104 56 1100 59L987 120Q982 122 980 118Q979 115 983 113Z" fill="url(#metal)"/>
</g>'''


def lantern(x, y, scale):
    return f'''<g transform="translate({x} {y}) scale({scale})"><g class="sway">
  <path d="M0 0v20" stroke="#c2a575" stroke-width="2"/>
  <path d="M-15 22Q-35 34 -29 66Q-26 80 -15 85L15 85Q28 79 30 61Q34 32 15 22Z"
        fill="url(#verm)" stroke="#ba7158" stroke-width="1.6"/>
  <g stroke="#802e3d" stroke-width="2.1" fill="none"><path d="M-23 32Q0 37 23 32M-29 45Q0 51 29 45M-30 59Q0 65 30 59M-27 73Q0 79 27 73"/>
  <path d="M-11 23Q-22 51 -11 84M11 23Q22 51 11 84" opacity=".6"/></g>
  <path d="M-15 22h30M-15 85h30" stroke="#e1b575" stroke-width="5"/>
  <path d="M0 88v16m0 -8l-4 9m4 -9l4 9" fill="none" stroke="#d59356" stroke-width="2.5"/>
</g></g>'''


def hero(data):
    s = data["summary"]
    title = "太鼓成绩日志"
    cutout = label(58, 149, title, 70, "#fff", klass="serif", style="letter-spacing:3px")
    defs = HANABI + '''<style>
.bachi { animation: strike 3.2s ease-in-out infinite }
.orbit { animation: revolve 8.6s linear infinite }
.reverse { animation: revolve 11.2s linear reverse infinite }
@keyframes revolve { to {transform:rotate(360deg)} }
.echo { transform-box:fill-box; transform-origin:center; animation: echo 3.2s ease-out infinite; opacity:0 }
@keyframes strike {
  0%,27%,100% {transform:rotate(0)}
  9% {transform:rotate(11deg)}
  14% {transform:rotate(-14deg)}
}
@keyframes echo { 0%,13% {opacity:0;transform:scale(.55)} 14% {opacity:.82} 41%,100% {opacity:0;transform:scale(1.24)} }
</style>''' + f'''
<radialGradient id="skin"><stop stop-color="#fcf0d1"/><stop offset=".72" stop-color="#ead4a8"/><stop offset="1" stop-color="#c3a079"/></radialGradient>
<radialGradient id="halo"><stop stop-color="#e26551" stop-opacity=".25"/><stop offset=".63" stop-color="#794555" stop-opacity=".14"/><stop offset="1" stop-color="#111728" stop-opacity="0"/></radialGradient>
<linearGradient id="ink" x2="1" y2=".4"><stop stop-color="#fff7e4"/><stop offset=".6" stop-color="#f8dfb0"/><stop offset="1" stop-color="#e9b773"/></linearGradient>
<linearGradient id="shine"><stop stop-color="#fff" stop-opacity="0"/><stop offset=".5" stop-color="#fffce8" stop-opacity=".82"/><stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>
<clipPath id="letters">{cutout}</clipPath>'''
    rows = []
    for x, star in ((339, "9"), (517, "10")):
        p = s["stars"][star]
        rows.append((x, f"★{star} 通关", f"{p['cleared']}/{p['total']}"))
    stats = []
    for x, name, value in [(62, "RATING V2", f"{s['rating']:.2f}"),
                            (218, "段位", s["dan"] or "—"), *rows, (697, "金冠", s["gold"])]:
        stats.append(label(x, 218, name, 18, "#e2cfaf", style="letter-spacing:1px"))
        stats.append(label(x, 264, value, 38, "#ffda87" if x in (62, 697) else "#f3eede", klass="digits"))
    petals = []
    for i, (x, y, angle, size) in enumerate(((688, 60, 24, 1), (750, 133, -68, .8),
                                             (821, 263, 80, .66), (1090, 218, 150, .72),
                                             (1102, 149, -10, .8), (625, 122, 80, .65))):
        petals.append(f'<g transform="translate({x} {y}) rotate({angle}) scale({size})">'
                      f'<path class="petal" style="animation-delay:-{i * .7}s" '
                      'd="M0 0Q-13 -2 -14 -12L-9 -11L-7 -16Q2 -12 0 0Z" fill="#f3a6a4"/></g>')
    return plate(320, title, f"{s['date']} · Rating V2 {s['rating']:.2f} · {s['dan'] or '段位未记录'} · 金冠 {s['gold']} 张",
                 f'''
<path d="M688 314L921 3H1192V315Z" fill="url(#waves)" opacity=".18"/>
{firework(648, 84, 60, '#ffba64', 2.1)}
{firework(746, 112, 34, '#80ede2', 4.8)}
{firework(853, 56, 39, '#ff867a', 1.2)}
{firework(1133, 231, 48, '#80ede2', 3.2)}
{firework(1135, 135, 27, '#ffd165', .5)}
<ellipse cx="951" cy="166" rx="238" ry="167" fill="url(#halo)"/>
{stardust(590, 24, 208, 123, 16)}{stardust(803, 31, 371, 253, 30)}
<g transform="translate(956 171)">
  <g class="orbit">
    <path d="M-139 0A139 139 0 0 1 -56 -127M139 0A139 139 0 0 1 56 127" fill="none"
          stroke="#f9b972" stroke-width="2.5" stroke-dasharray="78 6 12 7 3 4"/>
    <circle cx="-139" r="18" fill="url(#spark)"/><use x="-139" href="#star"/>
    <circle cx="139" r="15" fill="url(#spark)"/><use x="139" href="#star"/>
  </g>
  <g class="reverse">
    <circle r="132" fill="none" stroke="#77fbe9" stroke-width="2" stroke-dasharray="2 7 2 6 66 55" opacity=".85"/>
    <circle cy="-132" r="4" fill="#adfff1"/><circle cy="132" r="4" fill="#adfff1"/>
  </g>
</g>
<g fill="none" stroke="#e0ae79" opacity=".65">
  <circle cx="956" cy="175" r="125" stroke-dasharray="232 13 38 9" stroke-width="1.5"/>
  <circle class="echo" cx="945" cy="181" r="128" stroke="#ff8461" stroke-width="3"/>
  <circle class="echo" cx="945" cy="181" r="128" stroke="#5ce3db" stroke-width="3" style="animation-delay:-1.6s"/>
</g>
{lantern(784, 2, .59)}{lantern(1134, 2, .83)}
{drum()}{''.join(petals)}
<path d="M59 58h32m-26 -6h20" fill="none" stroke="#ed8c69" stroke-width="3"/>
{label(105, 63, "国服魔王  /  表谱・里谱", 19, "#e3cda9", style="letter-spacing:2px")}
{label(498, 63, s['date'].replace('-', '.'), 20, "#e3cda9", anchor="end", klass="digits", style="letter-spacing:1.5px")}
{label(58, 149, title, 70, "url(#ink)", klass="serif", style="letter-spacing:3px")}
<g transform="translate(545 122) rotate(6)">
  <rect x="-17" y="-30" width="34" height="63" rx="4" fill="#c83935"/>
  <rect x="-14" y="-27" width="28" height="57" rx="2" fill="none" stroke="#ffdfb4"/>
  {label(0,-4,"阿",22,"#fff1d6",anchor="middle",klass="serif")}
  {label(0,22,"言",22,"#fff1d6",anchor="middle",klass="serif")}
</g>
<g class="motion-only" clip-path="url(#letters)"><rect x="-160" y="77" width="125" height="80" fill="url(#shine)">
  <animate attributeName="x" values="-160;540;540" keyTimes="0;.38;1" dur="7s" repeatCount="indefinite"/>
</rect></g>
<path d="M61 180H763M61 287H763" stroke="#c49662" stroke-opacity=".6"/>
<path class="glint" d="M61 180H763M763 287H61" stroke="#ffdfa0" stroke-width="2" stroke-dasharray="34 149"/>
<path d="M191 204v64M314 204v64M494 204v64M672 204v64" stroke="#bfa373" opacity=".42"/>
{''.join(stats)}''', defs)


def pages_cta(data):
    text = f"夜祭互动鼓台 · {len(data['progress'])} 张谱面星图"
    bars = []
    for i in range(16):
        h = 5 + (i * 7) % 17
        colour = "#ff9a76" if i % 4 < 2 else "#80e3da"
        bars.append(f'<path class="level" style="animation-delay:-{i * .19:.2f}s" '
                    f'd="M{i * 11} -{h}v{2*h}" stroke="{colour}"/>')
    defs = """<style>
.level { animation: level 1.7s ease-in-out infinite }
.advance { animation: advance 2.4s ease-in-out infinite }
@keyframes level { 0%,100% {transform:scaleY(.32);opacity:.52} 42% {transform:scaleY(1.3);opacity:1} }
@keyframes advance { 0%,100% {transform:translateX(-6px)} 50% {transform:translateX(13px)} }
</style>"""
    return plate(110, "进入夜祭互动鼓台", text, f'''
<path d="M705 106l113 -102h374v102Z" fill="url(#waves)" opacity=".16"/>
{stardust(488, 28, 175, 54, 9)}
<g transform="translate(497 55)" stroke-width="5" stroke-linecap="round">{''.join(bars)}</g>
<rect x="10" y="9" width="1180" height="92" rx="7" stroke="url(#metal)" fill="none"/>
<rect class="glint" x="10" y="9" width="1180" height="92" rx="7" stroke="#ed775b" stroke-width="2" stroke-dasharray="135 650" fill="none"/>
<g transform="translate(66 55)"><circle r="30" class="ripple" stroke="#e1a264" fill="none"/>
  <circle r="24" fill="url(#verm)" stroke="#ebbd82" stroke-width="1.5"/>
  <circle r="18.5" fill="none" stroke="#f8d7a6" stroke-width="1.5"/>
  <circle class="motion-only" r="25" fill="none" stroke="#ef9a80" opacity="0">
    <animate attributeName="r" values="24;33;33" keyTimes="0;.65;1" dur="3.2s" repeatCount="indefinite"/>
    <animate attributeName="opacity" values=".7;0;0" keyTimes="0;.65;1" dur="3.2s" repeatCount="indefinite"/>
  </circle>
  <path d="M-4 -10L9 0L-4 10Z" fill="#fff1d3"/>
</g>
{label(119, 72, "进入夜祭互动鼓台", 43, klass="serif")}
{label(986, 65, '16 拍挑战　·　' + str(len(data['progress'])) + ' 张谱面', 27, '#e1caa2', anchor='end')}
<g class="advance"><circle cx="1128" cy="55" r="22" fill="url(#spark)"/>
<path d="M1043 55h85m-17 -15l17 15l-17 15" stroke="#fbd69a" stroke-width="3" fill="none" stroke-linecap="round" stroke-linejoin="round"/></g>''', defs)


def donka():
    notes = []
    for i in range(-1, 32):
        color = "#f37569" if i % 2 == 0 else "#5cd7cd"
        notes.append(f'<g transform="translate({40 * i} 22)">'
                     f'<circle r="8.7" fill="#19273a" stroke="{color}" stroke-width="1.4"/>'
                     f'<circle r="5.6" fill="{color}"/></g>')
    return plate(44, "咚与咔", "红蓝鼓点沿轨道交替前行。", f'''
<path d="M8 22h1184" stroke="#867c76" stroke-width="1"/>
<g clip-path="url(#track)"><g class="march">{''.join(notes)}</g></g>
<path class="motion-only" d="M22 13v18" stroke="#ffe0af" stroke-width="2">
  <animate attributeName="opacity" values=".15;.7;.15" dur="2s" repeatCount="indefinite"/>
</path>
<path d="M12 12v20M1188 12v20" stroke="#e4c798" stroke-width="2"/>''',
                 '<clipPath id="track"><rect x="22" y="8" width="1156" height="28"/></clipPath>')


def mizuhiki():
    strands = []
    for dy, color in ((-2, "#a96551"), (0, "#ffd78e"), (2, "#d79854")):
        strands.append(f'<path transform="translate(0 {dy})" stroke="{color}" '
                       'd="M10 27C172 27 310 13 440 22S535 32 559 22L586 8Q594 5 601 12L622 31Q629 38 638 31L647 24C699 8 746 19 794 22S1015 29 1190 16"/>')
    for dy, color in ((-2, "#88394c"), (0, "#f4716a"), (2, "#bc4e55")):
        strands.append(f'<path transform="translate(0 {dy})" stroke="{color}" '
                       'd="M10 16C172 16 348 35 455 24S537 12 558 21L587 35Q594 38 601 31L622 12Q630 5 637 12L646 19C694 34 750 25 794 22S1015 15 1190 27"/>')
    return plate(44, "金红水引", "金线与朱线交编成菱结。", f'''
<g stroke-width="1.6" fill="none">{''.join(strands)}</g>
<path class="glint" d="M22 27Q169 26 290 21M924 23Q1077 24 1178 17" stroke="#fff0c7" stroke-width="1.5"
      stroke-dasharray="15 125" fill="none"/>
<path d="M604 22l8 -7l8 7l-8 7Z" fill="#182238" stroke="#eec98a" stroke-width="1.5"/>
<circle class="motion-only" cx="612" cy="22" r="1.7" fill="#ffdfa0">
  <animate attributeName="opacity" values=".1;.85;.1" dur="4s" repeatCount="indefinite"/>
</circle>''')


def firework(x, y, radius, color, delay):
    """升空轨迹、主花和落金共用时间轴，用负延时交替绽放。"""
    rays, sparks = [], []
    for i in range(24):
        angle = math.tau * i / 24
        r = radius * (.67 if i % 2 else 1)
        dx, dy = math.cos(angle) * r, math.sin(angle) * r
        rays.append(f'M{dx*.28:.1f} {dy*.28:.1f}L{dx*.86:.1f} {dy*.86:.1f}')
        sparks.append(f'M{dx:.1f} {dy:.1f}v.6')
    return f'''<g transform="translate({x} {y})" style="--start:-{delay}s;--rise:{radius+12}px" stroke-linecap="round">
  <g class="launch motion-only" opacity="0">
    <rect x="-1.6" width="3.2" height="24" fill="url(#trail)"/>
    <circle r="13" fill="url(#spark)"/><circle r="2.6" fill="#ffefba"/>
  </g>
  <g class="bloom">
    <circle r="{radius*.88:.1f}" fill="url(#spark)" opacity=".45"/>
    <path d="{''.join(rays)}" stroke="{color}" stroke-width="1.9" fill="none"/>
    <use href="#star"/>
  </g>
  <path class="shower" d="{''.join(sparks)}" stroke="#ffe198" stroke-width="3.2" fill="none"/>
</g>'''


def footer(data):
    stamp = data["summary"]["date"]
    return plate(140, "夜祭花火", f"成绩更新至 {stamp}。", f'''
<path d="M6 134v-12q300 -49 540 7q212 -34 649 -24v29Z" fill="url(#waves)" opacity=".24"/>
{firework(63, 54, 27, '#80e7da', 4.7)}{firework(157, 69, 53, '#ffb961', 2)}
{firework(261, 51, 34, '#ef857e', .2)}{firework(938, 74, 31, '#ffb961', 3.9)}
{firework(1034, 62, 50, '#ff8a76', 1.2)}{firework(1131, 82, 31, '#86cfc8', 3)}
{stardust(33, 22, 384, 96, 20)}{stardust(795, 24, 374, 86, 21)}
{label(600, 72, "太鼓成绩日志", 34, klass="serif", anchor="middle", style="letter-spacing:4px")}
{label(600, 105, '成绩记录更新至  ' + stamp, 18, '#dfcba8', anchor='middle')}
<path d="M339 68h69m384 0h69" stroke="url(#metal)" stroke-width="1.5"/>
<path d="M418 68l5 -4l5 4l-5 4ZM772 68l5 -4l5 4l-5 4Z" fill="#dba96d"/>''', HANABI)


def write_changed(path, content):
    """先写同目录临时文件，避免中途退出留下截断的 JS 或 SVG。"""
    raw = content.encode("utf-8")
    if path.exists() and raw == path.read_bytes():
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    handle = NamedTemporaryFile(dir=path.parent, delete=False)
    temp = Path(handle.name)
    try:
        with handle:
            handle.write(raw)
        temp.replace(path)
    finally:
        temp.unlink(missing_ok=True)


def main():
    data = load_data()
    assets = {
        "hero-banner.svg": hero(data), "pages-cta.svg": pages_cta(data),
        "divider-donka.svg": donka(), "divider-mizuhiki.svg": mizuhiki(),
        "footer-hanabi.svg": footer(data),
    }
    script = render_js(data, DATA_JS)
    for name, xml in assets.items():
        ElementTree.fromstring(xml)
        if len(xml.encode("utf-8")) > 80_000:
            raise ValueError(f"{name} 超出 80 KB")
    for name, xml in assets.items():
        write_changed(SVG_DIR / name, xml)
    write_changed(DATA_JS, script)
    print(f"完成：{len(data['progress'])} 张谱面，{len(data['tiers'])} 个十星档位，{len(assets)} 张 SVG。")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, TypeError, KeyError, ElementTree.ParseError) as error:
        sys.exit(f"展台构建失败：{error}")
