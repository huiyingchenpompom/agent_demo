"""Public contract tests. All data is fictional and no network is needed."""
import json
from pathlib import Path
import unittest

from aftercare.retrieval import search


class RetrievalTests(unittest.TestCase):
    def test_three_distinct_black_screen_articles(self):
        for model, version, article, phrase in (
            ("VISION-G1", "2.0", "G2-01", "有效帧数"),
            ("VISION-G1", "1.0", "G1-01", "帧序号"),
            ("VISION-U2", "1.0", "U1-01", "已完成传输数"),
        ):
            with self.subTest(model=model, version=version):
                hit = search(model, version, "相机昨天还好，今天黑屏了")[0]
                self.assertEqual(hit["id"], article)
                self.assertIn(phrase, hit["text"])
                self.assertGreater(hit["score"], 0)

    def test_refuse_unknown_scope_and_unrelated_questions(self):
        for model, version, question in (
            ("VISION-Z9", "1.0", "掉帧"),
            ("VISION-G1", "2", "掉帧"),
            ("VISION-U2", "2.0", "不识别"),
            ("VISION-G1", "1.0", "  　"),
            ("VISION-G1", "2.0", "这台设备的保修日期是什么？"),
            ("VISION-G1", "2.0", "能否退货？"),
            ("VISION-U2", "1.0", "采集状态"),
        ):
            with self.subTest(question=question):
                self.assertEqual(search(model, version, question), [])

    def test_guard_against_conflicts(self):
        for query in ("vision u2 图像偏色", "VISION-U2 掉帧", "固件是1.0，怎么老掉帧",
                      "固件版本：１．０，黑屏", "VISION-G1 和 VISION-U2 均离线"):
            with self.subTest(query=query):
                self.assertEqual(search("VISION-G1", "2.0", query), [])
        self.assertEqual(search("vision-g1", "2.0", "VISION-G1 固件 v2.0 离线")[0]["id"], "G2-03")

    def test_non_literal_queries(self):
        for q, expected in (("掉线了", "U1-03"), ("帧号跳", "U1-02"),
                            ("发绿", "U1-05"), ("没有画面", "U1-01"),
                            ("控制器发了脉冲", "U1-04")):
            with self.subTest(query=q):
                self.assertEqual(search("VISION-U2", "1.0", q)[0]["id"], expected)

    def test_results_are_fresh_and_limited(self):
        args = ("VISION-U2", "1.0", "黑屏、掉帧和偏色")
        original = search(*args)
        self.assertEqual(len(original), 3)
        self.assertEqual(search(*args, limit=0), [])
        self.assertEqual(search(*args, limit=-1), [])
        self.assertEqual(search(*args, limit=1), original[:1])
        original[0]["text"] = "caller mutation"
        self.assertNotEqual(original, search(*args))

    def test_all_labeled_examples_have_valid_scope_and_verbatim_sources(self):
        root = Path(__file__).resolve().parents[1]
        records = json.loads((root / "aftercare" / "manuals.json").read_text(encoding="utf-8"))
        by_id = {a["id"]: a for a in records}
        self.assertEqual(len(records), len(by_id))
        for line in (root / "eval" / "cases.jsonl").read_text(encoding="utf-8").splitlines():
            case = json.loads(line)
            scope = (case["model"], case["version"])
            if case["expected"]:
                entry = by_id[case["expected"]]
                self.assertEqual((entry["model"], entry["version"]), scope)
            hits = search(*scope, case["query"])
            for hit in hits:
                self.assertEqual((hit["model"], hit["version"]), scope)
                original = by_id[hit["id"]]
                self.assertEqual(hit["text"], original["text"])
                self.assertEqual(hit["title"], original["title"])


if __name__ == "__main__":
    unittest.main()
