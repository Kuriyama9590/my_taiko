"""Import the scores already synced to Kinoko into the local arcade log."""

import argparse
import csv
import io
import json
import os
import re
import sys
import tempfile
import unicodedata
from collections import defaultdict
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


RECORDS = Path(__file__).resolve().parent / "records"
PROGRESS = RECORDS / "9-10-star-progress.csv"
LATEST = RECORDS / "kinoko-scores-latest.csv"
API = "https://kinoko.zorua.cn/api/v1/scores/hiroba"
FACE = {4: "表谱", 5: "里谱"}
CROWNS = ("无", "银", "金", "虹")
SONG_ID = "机台曲目ID"
BEST_SCORE = "菌菌查到的机台最高分"
COUNTERS = ("控制台良", "控制台可", "控制台不可")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def get_scores(player_id):
    key = os.environ.get("KINOKO_API_KEY", "").strip()
    if not key:
        location = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / ".config"))
        key_file = location / "my_taiko" / "kinoko-api-key"
        try:
            key = key_file.read_text(encoding="utf-8").strip()
        except FileNotFoundError:
            raise ValueError(f"找不到菌菌密钥。请配置 {key_file}。") from None
    if not re.fullmatch(r"tk_[A-Za-z0-9_-]+", key):
        raise ValueError("菌菌密钥格式无效。")

    query = urlencode({"player_id": player_id, "server": "cn"})
    request = Request(f"{API}?{query}", headers={"Authorization": f"Bearer {key}"})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=25) as response:
        records = json.load(response)["data"]["playedRecords"]
    if records["userid"] != player_id or records["server"] != "cn":
        raise ValueError("菌菌返回的玩家或服务器与请求不一致。")

    scores = {}
    for item in records["scoreInfo"]:
        level = int(item["level"])
        if level not in FACE:
            continue
        song = item.get("song_detail") or {}
        stars = str(song.get(f"level_{level}"))
        if stars not in {"9", "10"}:
            continue
        score = int(item["high_score"])
        plays = int(item["stage_cnt"])
        if not score and not plays:
            continue
        chart = (str(item["song_no"]), FACE[level])
        title = song.get("song_name") or song.get("song_name_jp")
        if not title or chart in scores:
            raise ValueError("菌菌响应含重复谱面或缺少曲名。")
        crown = next(
            (name for field, name in (
                ("dondaful_combo_cnt", "虹"), ("full_combo_cnt", "金"),
                ("clear_cnt", "银"),
            ) if int(item[field]) > 0),
            "无",
        )
        scores[chart] = {
            SONG_ID: chart[0], "星级": stars, "谱面": chart[1], "曲名": title,
            "日文曲名": song.get("song_name_jp") or "",
            "曲目副标题／作者": song.get("subtitle") or "",
            "机台最高分": score, "良": int(item["good_cnt"]),
            "可": int(item["ok_cnt"]), "不可": int(item["ng_cnt"]),
            "皇冠": crown, "游玩次数": plays,
            "最高分时间": item.get("highscore_datetime") or "",
        }
    if not scores:
        raise ValueError("菌菌未返回九星或十星的有效成绩。")
    return scores


def title_key(stars, face, name):
    normalized = unicodedata.normalize("NFKC", name).casefold()
    return stars, face, "".join(ch for ch in normalized if ch.isalnum())


def match_charts(rows, scores):
    # Titles can locate the first match. Once linked, use the game ID and difficulty.
    by_title = defaultdict(set)
    for chart, score in scores.items():
        for title in (score["曲名"], score["日文曲名"]):
            if title:
                by_title[title_key(score["星级"], score["谱面"], title)].add(chart)

    matches = {}
    candidates = defaultdict(list)
    for index, row in enumerate(rows):
        if row.get(SONG_ID):
            chart = row[SONG_ID], row["谱面"]
            if chart in scores:
                if chart in matches:
                    raise ValueError("总表中同一个机台谱面已对应多行。")
                matches[chart] = index
            continue

        key = title_key(row["星级"], row["谱面"], row["曲名"])
        possible = by_title[key]
        if len(possible) > 1:
            by_author = {
                chart for chart in possible
                if row["控制台曲目副标题／作者"]
                and scores[chart]["曲目副标题／作者"] == row["控制台曲目副标题／作者"]
            }
            # Older console exports used category names for some empty subtitles.
            # An exact previously recorded score and all three counts can identify that row.
            previous = tuple(row[column] for column in (BEST_SCORE, *COUNTERS))
            same_result = {
                chart for chart in possible
                if previous == tuple(
                    str(scores[chart][field]) for field in ("机台最高分", "良", "可", "不可")
                )
            }
            possible = by_author or same_result
        if len(possible) == 1:
            candidates[next(iter(possible))].append(index)

    for chart, indexes in candidates.items():
        if len(indexes) == 1 and chart not in matches:
            matches[chart] = indexes[0]
    return matches


def update_progress(rows, scores, matches):
    played = improved = 0
    for chart, index in matches.items():
        row, score = rows[index], scores[chart]
        row[SONG_ID] = chart[0]
        played += row["游玩状态"] == "截至快照无记录"
        old_crown = row["皇冠"] if row["皇冠"] in CROWNS else "无"
        crown = max(old_crown, score["皇冠"], key=CROWNS.index)
        row["皇冠"] = crown
        row["游玩状态"] = "已通关" if crown != "无" else "已玩未通关"
        if score["机台最高分"] >= int(row[BEST_SCORE] or "0"):
            improved += bool(row[BEST_SCORE]) and score["机台最高分"] > int(row[BEST_SCORE])
            row[BEST_SCORE] = str(score["机台最高分"])
            for column, field in zip(COUNTERS, ("良", "可", "不可"), strict=True):
                row[column] = str(score[field])
        if score["曲目副标题／作者"]:
            row["控制台曲目副标题／作者"] = score["曲目副标题／作者"]
    return played, improved


def write_csv(path, columns, rows):
    buffer = io.StringIO(newline="")
    csv_writer = csv.DictWriter(buffer, fieldnames=columns)
    csv_writer.writeheader()
    csv_writer.writerows(rows)
    content = buffer.getvalue().encode("utf-8-sig")
    if path.exists() and path.read_bytes() == content:
        return
    pending = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(pending.name)
    try:
        with pending:
            pending.write(content)
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--player-id", default="20159783", help="国服鼓众广场用户 ID")
    parser.add_argument("--dry-run", action="store_true", help="读取和核对成绩，无需写文件")
    args = parser.parse_args()

    scores = get_scores(args.player_id)
    with PROGRESS.open(encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        columns = list(reader.fieldnames or [])
        if SONG_ID not in columns:
            columns.append(SONG_ID)
        rows = list(reader)
    matches = match_charts(rows, scores)
    played, improved = update_progress(rows, scores, matches)
    latest = sorted((
        {**score, "总表对应": "已对应" if chart in matches else "待对应"}
        for chart, score in scores.items()
    ), key=lambda score: (
        score["星级"], -score["机台最高分"], int(score[SONG_ID]), score["谱面"],
    ))

    if not args.dry_run:
        write_csv(LATEST, list(latest[0]), latest)
        write_csv(PROGRESS, columns, rows)
    result = "核对完成" if args.dry_run else "刷新完成"
    print(f"{result}。读取 {len(scores)} 条九星和十星成绩，更新范围覆盖总表 {len(matches)} 个谱面。")
    print(f"新增游玩记录 {played} 个，已有记录提分 {improved} 个，明细中另有 {len(scores) - len(matches)} 条待对应或限定谱面。")


if __name__ == "__main__":
    try:
        main()
    except HTTPError as error:
        print(f"菌菌 API 请求失败（HTTP {error.code}）。", file=sys.stderr)
        raise SystemExit(1) from None
    except (URLError, TimeoutError):
        print("无法连接菌菌 API。", file=sys.stderr)
        raise SystemExit(1) from None
    except (KeyError, TypeError, json.JSONDecodeError):
        print("菌菌响应或本地总表的格式有变动，请检查数据结构。", file=sys.stderr)
        raise SystemExit(1) from None
    except (OSError, ValueError) as error:
        print(f"刷新失败。{error}", file=sys.stderr)
        raise SystemExit(1) from None
