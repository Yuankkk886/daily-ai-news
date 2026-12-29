import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from collect_news import (  # noqa: E402
    CollectError,
    build_prompt,
    build_queries,
    collect,
    filter_seen,
    missing_env,
    parse_llm_json,
)

LLM_OUTPUT = json.dumps(
    {
        "date": "2026-12-30",
        "highlights": "要点",
        "focus": "关注",
        "items": [
            {
                "category": "模型与产品",
                "title": "新模型发布",
                "summary": "摘要",
                "whyItMatters": "重要",
                "sourceUrl": "https://example.com/a",
            },
            {
                "category": "研究",
                "title": "往期已推送的新闻",
                "summary": "摘要",
                "whyItMatters": "重要",
                "sourceUrl": "https://example.com/old",
            },
        ],
    },
    ensure_ascii=False,
)


class ParseTest(unittest.TestCase):
    def test_plain_json(self):
        self.assertEqual(parse_llm_json(LLM_OUTPUT)["date"], "2026-12-30")

    def test_code_fence(self):
        self.assertEqual(
            parse_llm_json(f"```json\n{LLM_OUTPUT}\n```")["highlights"], "要点"
        )

    def test_garbage(self):
        with self.assertRaises(CollectError):
            parse_llm_json("没有 JSON")


class PromptAndQueriesTest(unittest.TestCase):
    def test_queries_cover_regions_and_languages(self):
        queries = build_queries("2026-12-30")
        self.assertGreaterEqual(len(queries), 6)
        joined = " ".join(q["query"] for q in queries)
        self.assertIn("人工智能", joined)
        self.assertTrue(any("인공지능" in q["query"] for q in queries))

    def test_prompt_requires_cross_check(self):
        prompt = build_prompt("2026-12-30", [], ["旧标题"])
        self.assertIn("交叉核对", prompt)
        self.assertIn("信息茧房", prompt)
        self.assertIn("旧标题", prompt)


class CollectMockTest(unittest.TestCase):
    def test_collect_with_mocks_dedupes_against_past(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "briefings.json"
            data.write_text(
                json.dumps(
                    {
                        "briefings": [
                            {
                                "date": "2026-12-29",
                                "highlights": "旧",
                                "focus": "",
                                "items": [
                                    {
                                        "category": "研究",
                                        "title": "往期已推送的新闻",
                                        "summary": "s",
                                        "whyItMatters": "w",
                                        "sourceUrl": "https://example.com/old",
                                    }
                                ],
                            }
                        ]
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

            def fake_search(query):
                return [
                    {
                        "title": "来源",
                        "url": "https://example.com/a",
                        "content": "内容",
                    }
                ]

            briefing = collect(
                "2026-12-30",
                search_fn=fake_search,
                llm_fn=lambda prompt: LLM_OUTPUT,
                data_path=data,
            )
            self.assertEqual([i["title"] for i in briefing["items"]], ["新模型发布"])

    def test_missing_env(self):
        self.assertEqual(missing_env({}), ["SEARCH_API_KEY", "LLM_API_KEY"])
        self.assertEqual(
            missing_env({"SEARCH_API_KEY": "x", "LLM_API_KEY": "y"}), []
        )

    def test_filter_seen_by_url(self):
        briefing = json.loads(LLM_OUTPUT)
        filtered = filter_seen(briefing, [], ["https://example.com/old"])
        self.assertEqual(len(filtered["items"]), 1)


if __name__ == "__main__":
    unittest.main()
