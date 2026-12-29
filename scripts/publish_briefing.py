#!/usr/bin/env python3
"""校验一期简报 JSON，并按日期 upsert 到 data/briefings.json。

用法：
    python3 scripts/publish_briefing.py examples/briefing.example.json
    python3 scripts/publish_briefing.py briefing.json --data data/briefings.json

同一日期已存在时整期替换；条目标题在同一期内重复时报错。
只使用标准库。
"""
from __future__ import annotations

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_DATA = ROOT / "data" / "briefings.json"

ITEM_FIELDS = ("category", "title", "summary", "whyItMatters", "sourceUrl")


class BriefingError(ValueError):
    """简报数据不符合 schema。"""


def _require_str(obj: dict, field: str, where: str) -> str:
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip():
        raise BriefingError(f"{where} 的 {field} 必须是非空字符串")
    return value.strip()


def validate_briefing(raw: object) -> dict:
    """校验并规范化一期简报，返回只含已知字段的 dict。"""
    if not isinstance(raw, dict):
        raise BriefingError("简报必须是一个 JSON 对象")

    day = _require_str(raw, "date", "简报")
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
        raise BriefingError(f"date 格式应为 YYYY-MM-DD，收到：{day}")
    try:
        date.fromisoformat(day)
    except ValueError as exc:
        raise BriefingError(f"date 不是有效日期：{day}") from exc

    highlights = _require_str(raw, "highlights", "简报")
    focus = raw.get("focus", "")
    if focus is None:
        focus = ""
    if not isinstance(focus, str):
        raise BriefingError("简报的 focus 必须是字符串（可为空）")

    items_raw = raw.get("items")
    if not isinstance(items_raw, list) or not items_raw:
        raise BriefingError("简报的 items 必须是非空数组")
    if len(items_raw) > 20:
        raise BriefingError("简报的 items 超过 20 条，请只保留真正重要的消息")

    items = []
    seen_titles: set[str] = set()
    for i, item in enumerate(items_raw):
        where = f"items[{i}]"
        if not isinstance(item, dict):
            raise BriefingError(f"{where} 必须是 JSON 对象")
        clean = {field: _require_str(item, field, where) for field in ITEM_FIELDS}
        parsed = urlparse(clean["sourceUrl"])
        if parsed.scheme not in ("http", "https") or not parsed.netloc:
            raise BriefingError(f"{where} 的 sourceUrl 必须是 http/https 链接")
        key = clean["title"].lower()
        if key in seen_titles:
            raise BriefingError(f"{where} 标题与本期已有条目重复：{clean['title']}")
        seen_titles.add(key)
        items.append(clean)

    return {
        "date": day,
        "highlights": highlights,
        "focus": focus.strip(),
        "items": items,
    }


def load_store(path: Path) -> dict:
    if not path.exists():
        return {"briefings": []}
    try:
        store = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise BriefingError(f"{path} 不是有效 JSON：{exc}") from exc
    if not isinstance(store, dict) or not isinstance(store.get("briefings"), list):
        raise BriefingError(f"{path} 结构应为 {{\"briefings\": [...]}}")
    return store


def upsert_briefing(store: dict, briefing: dict) -> tuple[dict, bool]:
    """按日期插入或替换一期，返回 (新 store, 是否替换了已有期)。"""
    briefings = [b for b in store.get("briefings", []) if isinstance(b, dict)]
    replaced = any(b.get("date") == briefing["date"] for b in briefings)
    briefings = [b for b in briefings if b.get("date") != briefing["date"]]
    briefings.append(briefing)
    briefings.sort(key=lambda b: b.get("date", ""), reverse=True)
    return {"briefings": briefings}, replaced


def publish(briefing_raw: object, data_path: Path = DEFAULT_DATA) -> tuple[dict, bool]:
    briefing = validate_briefing(briefing_raw)
    store, replaced = upsert_briefing(load_store(data_path), briefing)
    data_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = data_path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(store, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp.replace(data_path)
    return briefing, replaced


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="校验并发布一期简报到 data/briefings.json")
    parser.add_argument("input", help="一期简报的 JSON 文件路径，或 - 表示从 stdin 读取")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="目标 briefings.json 路径")
    args = parser.parse_args(argv)

    try:
        text = sys.stdin.read() if args.input == "-" else Path(args.input).read_text(encoding="utf-8")
        briefing, replaced = publish(json.loads(text), Path(args.data))
    except (OSError, json.JSONDecodeError, BriefingError) as exc:
        print(f"发布失败：{exc}", file=sys.stderr)
        return 1

    action = "替换" if replaced else "新增"
    print(f"已{action} {briefing['date']} 期简报，共 {len(briefing['items'])} 条 -> {args.data}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
