import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from publish_briefing import BriefingError, publish, validate_briefing  # noqa: E402


def make_briefing(day="2026-12-30", title="测试新闻"):
    return {
        "date": day,
        "highlights": "要点",
        "focus": "关注",
        "items": [
            {
                "category": "研究",
                "title": title,
                "summary": "摘要",
                "whyItMatters": "重要",
                "sourceUrl": "https://example.com/news",
            }
        ],
    }


class ValidateTest(unittest.TestCase):
    def test_valid(self):
        briefing = validate_briefing(make_briefing())
        self.assertEqual(briefing["date"], "2026-12-30")
        self.assertEqual(len(briefing["items"]), 1)

    def test_bad_date(self):
        with self.assertRaises(BriefingError):
            validate_briefing(make_briefing(day="2026-13-40"))

    def test_missing_field(self):
        raw = make_briefing()
        del raw["items"][0]["summary"]
        with self.assertRaises(BriefingError):
            validate_briefing(raw)

    def test_bad_url(self):
        raw = make_briefing()
        raw["items"][0]["sourceUrl"] = "javascript:alert(1)"
        with self.assertRaises(BriefingError):
            validate_briefing(raw)

    def test_duplicate_title_in_issue(self):
        raw = make_briefing()
        raw["items"].append(dict(raw["items"][0]))
        with self.assertRaises(BriefingError):
            validate_briefing(raw)


class PublishTest(unittest.TestCase):
    def test_upsert_replaces_same_date_and_sorts_desc(self):
        with tempfile.TemporaryDirectory() as tmp:
            data = Path(tmp) / "briefings.json"
            publish(make_briefing("2026-12-29", "旧标题"), data)
            publish(make_briefing("2026-12-30", "新一期"), data)
            _, replaced = publish(make_briefing("2026-12-29", "修订标题"), data)
            self.assertTrue(replaced)
            store = json.loads(data.read_text(encoding="utf-8"))
            self.assertEqual(
                [b["date"] for b in store["briefings"]],
                ["2026-12-30", "2026-12-29"],
            )
            self.assertEqual(store["briefings"][1]["items"][0]["title"], "修订标题")


if __name__ == "__main__":
    unittest.main()
