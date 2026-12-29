#!/usr/bin/env python3
"""自动采集一期国际 AI 新闻简报并发布到 data/briefings.json。

流程：多地区/多语言/多类型来源搜索 -> 交给 OpenAI 兼容的 LLM 交叉核对、
筛选并生成符合 schema 的简报 JSON -> 校验 -> 按日期 upsert。

密钥只从环境变量读取，绝不硬编码：
    SEARCH_API_KEY   搜索 API 密钥（必填）
    SEARCH_API_URL   搜索 API 地址（可选，默认 Tavily 风格接口）
    LLM_API_KEY      LLM API 密钥（必填，如 DeepSeek 的 API Key）
    LLM_BASE_URL     OpenAI 兼容接口地址（可选，默认 https://api.deepseek.com）
    LLM_MODEL        模型名（可选，默认 deepseek-flash，按你的服务商修改）

搜索接口约定（Tavily 风格）：POST {"query": ..., "max_results": n}，
请求头 Authorization: Bearer <SEARCH_API_KEY>，
响应含 results 数组，每项至少有 title / url / content（或 snippet）。
换用其他搜索服务时，改 search_web() 一处即可。

用法：
    SEARCH_API_KEY=... LLM_API_KEY=... python3 scripts/collect_news.py
    python3 scripts/collect_news.py --dry-run   # 只打印生成的简报，不写入
    python3 scripts/collect_news.py --date 2026-12-30

只使用标准库。真实运行会产生搜索与 LLM 的 API 费用，见 README。
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parent))
from publish_briefing import (  # noqa: E402
    DEFAULT_DATA,
    BriefingError,
    load_store,
    publish,
    validate_briefing,
)

DEFAULT_SEARCH_API_URL = "https://api.tavily.com/search"
DEFAULT_LLM_BASE_URL = "https://api.deepseek.com"
DEFAULT_LLM_MODEL = "deepseek-flash"

REQUIRED_ENV = ("SEARCH_API_KEY", "LLM_API_KEY")


class CollectError(RuntimeError):
    pass


def missing_env(env: dict | None = None) -> list[str]:
    env = os.environ if env is None else env
    return [name for name in REQUIRED_ENV if not env.get(name, "").strip()]


def build_queries(day: str) -> list[dict]:
    """多地区、多语言、多类型来源的搜索词，主动跳出信息茧房。"""
    return [
        {"region": "北美/官方与媒体", "query": f"AI model release announcement {day} OpenAI Anthropic Google Meta"},
        {"region": "欧洲/学术与媒体", "query": f"artificial intelligence research paper Europe {day}"},
        {"region": "中国/官方与行业媒体", "query": f"人工智能 大模型 发布 {day}"},
        {"region": "韩国/媒体与产业", "query": f"인공지능 AI 반도체 뉴스 {day}"},
        {"region": "日本/学术与媒体", "query": f"生成AI 研究 発表 {day}"},
        {"region": "芯片与算力", "query": f"AI chip HBM GPU supply export control {day}"},
        {"region": "开发者工具", "query": f"AI coding agent developer tool release {day}"},
        {"region": "质疑与独立验证", "query": f"AI benchmark criticism independent evaluation {day}"},
    ]


def build_prompt(day: str, results: list[dict], seen_titles: list[str]) -> str:
    seen = "\n".join(f"- {t}" for t in seen_titles) or "（无）"
    sources = json.dumps(results, ensure_ascii=False, indent=2)
    return f"""你是国际 AI 新闻编辑。日期：{day}。下面是多地区、多语言、多类型来源的搜索结果。

要求：
1. 只选过去约 24 小时内真正重要的 5-8 条：新模型、AI 产品、开发者工具、重要研究、芯片与算力、主要公司动态、对写代码和做研究有实际影响的变化。
2. 跳出信息茧房：不要只依赖单一地区、语言或立场；对重要或有争议的宣称，查找可信的反方、质疑或独立验证并交叉核对。区分事实、宣称与观点，标注证据强弱；未验证的宣称明确写“待验证”，不要把传闻写成事实，也不要为了多样性降低事实标准。
3. 与已推送标题重复的不要再选。已推送标题：
{seen}
4. 语气中肯、就事论事，不夸张、不捧场。用中文写作。
5. 每条必须给出真实来源链接 sourceUrl，只能用搜索结果里出现过的 URL，不要编造。

只输出一个 JSON 对象，不要输出其他文字，结构如下：
{{"date": "{day}", "highlights": "今日要点，一段话", "focus": "今日最值得关注的一条及理由",
 "items": [{{"category": "分类", "title": "标题", "summary": "1-2句摘要",
             "whyItMatters": "为什么重要，含证据边界", "sourceUrl": "https://..."}}]}}

搜索结果：
{sources}
"""


def parse_llm_json(text: str) -> dict:
    """解析 LLM 输出的 JSON，容忍 ```json 代码围栏和前后杂字。"""
    if not isinstance(text, str) or not text.strip():
        raise CollectError("LLM 返回为空")
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.lower().startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start == -1 or end <= start:
        raise CollectError("LLM 输出中找不到 JSON 对象")
    try:
        parsed = json.loads(cleaned[start : end + 1])
    except json.JSONDecodeError as exc:
        raise CollectError(f"LLM 输出不是有效 JSON：{exc}") from exc
    if not isinstance(parsed, dict):
        raise CollectError("LLM 输出的 JSON 不是对象")
    return parsed


def filter_seen(briefing: dict, seen_titles: list[str], seen_urls: list[str]) -> dict:
    """去掉与往期标题/链接重复的条目（同日期重跑时由 upsert 整期替换）。"""
    titles = {t.strip().lower() for t in seen_titles}
    urls = {u.strip() for u in seen_urls}
    briefing = dict(briefing)
    briefing["items"] = [
        item
        for item in briefing.get("items", [])
        if item.get("title", "").strip().lower() not in titles
        and item.get("sourceUrl", "").strip() not in urls
    ]
    return briefing


def _post_json(url: str, payload: dict, api_key: str, timeout: int = 60) -> dict:
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        raise CollectError(f"请求 {url} 失败：HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
        raise CollectError(f"请求 {url} 失败：{exc}") from exc


def search_web(query: str, env: dict | None = None) -> list[dict]:
    env = os.environ if env is None else env
    url = env.get("SEARCH_API_URL") or DEFAULT_SEARCH_API_URL
    data = _post_json(url, {"query": query, "max_results": 5}, env["SEARCH_API_KEY"])
    results = []
    for item in data.get("results", []):
        if isinstance(item, dict) and item.get("url"):
            results.append(
                {
                    "title": item.get("title", ""),
                    "url": item["url"],
                    "content": item.get("content") or item.get("snippet") or "",
                }
            )
    return results


def call_llm(prompt: str, env: dict | None = None) -> str:
    env = os.environ if env is None else env
    base = (env.get("LLM_BASE_URL") or DEFAULT_LLM_BASE_URL).rstrip("/")
    data = _post_json(
        f"{base}/chat/completions",
        {
            "model": env.get("LLM_MODEL") or DEFAULT_LLM_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        },
        env["LLM_API_KEY"],
        timeout=180,
    )
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as exc:
        raise CollectError("LLM 响应结构不符合 OpenAI 兼容格式") from exc


def collect(day: str, search_fn=search_web, llm_fn=call_llm, data_path: Path = DEFAULT_DATA) -> dict:
    """采集并返回校验通过的简报（不写入）。search_fn/llm_fn 可注入以便测试。"""
    store = load_store(data_path)
    past = [b for b in store["briefings"] if b.get("date") != day]
    seen_titles = [i["title"] for b in past for i in b.get("items", [])]
    seen_urls = [i["sourceUrl"] for b in past for i in b.get("items", [])]

    results: list[dict] = []
    seen_result_urls: set[str] = set()
    for entry in build_queries(day):
        for result in search_fn(entry["query"]):
            if result["url"] not in seen_result_urls:
                seen_result_urls.add(result["url"])
                results.append({**result, "region": entry["region"]})
    if not results:
        raise CollectError("搜索没有返回任何结果，未生成简报")

    raw = parse_llm_json(llm_fn(build_prompt(day, results, seen_titles)))
    raw["date"] = day
    briefing = validate_briefing(filter_seen(raw, seen_titles, seen_urls))
    return briefing


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="自动采集并发布一期国际 AI 新闻简报")
    parser.add_argument("--date", help="简报日期 YYYY-MM-DD，默认 Asia/Shanghai 今天")
    parser.add_argument("--dry-run", action="store_true", help="只打印生成的简报，不写入数据文件")
    parser.add_argument("--data", default=str(DEFAULT_DATA), help="目标 briefings.json 路径")
    args = parser.parse_args(argv)

    missing = missing_env()
    if missing:
        print(
            "缺少环境变量：" + "、".join(missing) + "。\n"
            "本地运行前先设置，例如：\n"
            "  export SEARCH_API_KEY=你的搜索API密钥\n"
            "  export LLM_API_KEY=你的LLM_API密钥\n"
            "在 GitHub Actions 中请把它们配置为仓库 Secrets（见 README）。",
            file=sys.stderr,
        )
        return 2

    day = args.date or datetime.now(ZoneInfo("Asia/Shanghai")).date().isoformat()
    try:
        date.fromisoformat(day)
        briefing = collect(day, data_path=Path(args.data))
        if args.dry_run:
            print(json.dumps(briefing, ensure_ascii=False, indent=2))
            return 0
        _, replaced = publish(briefing, Path(args.data))
    except (CollectError, BriefingError, ValueError) as exc:
        print(f"采集失败：{exc}", file=sys.stderr)
        return 1

    action = "替换" if replaced else "新增"
    print(f"已{action} {briefing['date']} 期简报，共 {len(briefing['items'])} 条")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
