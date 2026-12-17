"""Exercise D1 anchoring, passage-local identity and rejection of conflicting evidence."""
import csv
import json
import unittest
from unittest.mock import patch

from anchors import OUT as OLD, data, verses
from batch import HERE, OUT
from episodes import Episodes
from event_query import grounded, resolve_event
from evidence import inputs
from links import LinkedGraph
from resolve import Resolver


class TestEvents(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        c, kings = inputs()
        cls.solver = Resolver(LinkedGraph(c, kings))
        cls.index = Episodes(cls.solver.g, kings)
        cls.prior = json.loads((OLD / "records.json").read_text())
        cls.examples = {k[-3:]: (q, src, cls.prior[k]["card"]) for k, q, src, _, _ in data("v3")
                        if k.startswith("V3_KIN")}
        cls.saved = json.loads((OUT / "records.json").read_text())

    def run_case(self, k, edit=lambda q: q):
        q, src, old = self.examples[k]
        return resolve_event(self.index, self.solver, edit(q), src, old)

    def test_routes(self):
        expected = dict(A11="FFM", A12="O", A13="FFE", B01="FM", B04="M", B16="MF", B22="FH")
        for k in self.examples:
            result = self.run_case(k)
            self.assertEqual(result and result["code"], expected.get(k), k)
            saved = self.saved["V3_KIN_" + k]["event"]
            self.assertEqual(json.loads(json.dumps(result)), saved)

    def test_every_scene_verse_required(self):
        deleted = 0
        for k, (q, src, old) in self.examples.items():
            result = self.run_case(k)
            if not result:
                continue
            for u in result["scene"]:
                reduced = verses(src)
                del reduced[u]
                with patch("event_query.verses", return_value=reduced):
                    self.assertIsNone(resolve_event(self.index, self.solver, q, src, old))
                deleted += 1
        self.assertEqual(deleted, 18)

    def test_no_unrelated_name_or_homonym(self):
        edits = {"A11": ("以拿", "所羅門"), "A12": ("所羅門", "押沙龍"), "A13": ("米迦", "大衛"),
                 "B01": ("以挪士", "雅各"), "B04": ("約翰", "彼得"), "B16": ("以色列王", "猶大王"),
                 "B22": ("父家承受產業", "父家分享食物")}
        for k, (old, replacement) in edits.items():
            self.assertIn(old, self.examples[k][0])
            self.assertIsNone(self.run_case(k, lambda q: q.replace(old, replacement)), k)

    def test_reverse_and_extra(self):
        self.assertIsNone(self.run_case("A11", lambda q: q.replace("是以拿的甚麼人", "以拿是她的甚麼人")))
        self.assertIsNone(self.run_case("B16", lambda q: q.replace("她的父親", "她的母親")))
        self.assertIsNone(self.run_case("A12", lambda q: q.replace("還是死了", "病好了")))
        for k in ("A11", "A12", "A13", "B01", "B04", "B16", "B22"):
            self.assertIsNone(self.run_case(k, lambda q: q + "她幾歲？"))

    def test_changed_valid_target_and_rewording(self):
        self.assertEqual(self.run_case("A11", lambda q: q.replace("以拿", "該隱"))["code"], "M")
        self.assertEqual(self.run_case("B01", lambda q: q.replace("以挪士", "塞特"))["code"], "M")
        self.assertEqual(self.run_case("A13", lambda q: q.replace("亞倫", "摩西"))["code"], "FF")
        self.assertEqual(self.run_case("B04", lambda q: q.replace("約翰", "雅各"))["code"], "M")
        self.assertEqual(self.run_case("A11", lambda q: q.replace("那個女人", "那位女人")
                                      .replace("甚麼", "什麼"))["code"], "FFM")

    def test_variations_with_original_retrieval(self):
        with (HERE / "variations.tsv").open() as f:
            for row in csv.DictReader(f, delimiter="\t"):
                with self.subTest(k=row["qid"], category=row["category"]):
                    result = self.run_case(row["qid"], lambda _: row["question"])
                    self.assertEqual(result["code"] if result else "-", row["expected"])

    def test_no_global_merge(self):
        g = self.solver.g
        ids = self.run_case("A11")["ids"]
        self.assertTrue(ids[1].startswith("role/"))
        self.assertNotIn(ids[1], g.people)
        self.assertNotIn(ids[2], g.parents(next(iter(g.by_name["以諾"]))))
        for k in ("B22", "A12", "B04"):
            self.assertNotIn(self.run_case(k)["actor"], g.people)
        self.assertNotIn("馬利亞", self.run_case("B04")["answer"])

    def test_witness_and_identity_conflicts(self):
        g = self.solver.g
        result = self.run_case("A13")
        for u in result["outside"]:
            with patch.dict(g.verses, {u: ""}):
                self.assertIsNone(self.run_case("A13"))
        with patch.dict(g.people[result["actor"]], kin_conflict=True):
            self.assertIsNone(self.run_case("A13"))
        # Force two equally supported candidates rather than choosing one by order.
        episode = next(x for x in self.index.items if x.kind == "office")
        with patch.object(self.index, "items", [episode, episode]):
            self.assertIsNone(self.run_case("A13"))

    def test_half_verse(self):
        q, src, _ = self.examples["A12"]
        row = next(x for x in self.index.items if x.kind == "earlier_child")
        seen = verses(src)
        self.assertTrue(grounded(self.index, row, q, seen))
        seen[row.scene[0]] = "孩子，使他得重病。"
        self.assertFalse(grounded(self.index, row, q, seen))

    def test_previous_card_has_priority(self):
        for k, (q, src, _) in self.examples.items():
            self.assertIsNone(resolve_event(self.index, self.solver, q, src, dict(full="evidence", status="pair")))


if __name__ == "__main__":
    unittest.main()
