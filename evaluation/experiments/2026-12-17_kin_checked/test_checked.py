"""Regression tests on the pinned graph, cached D1 retrieval and adversarial variants."""
from copy import deepcopy
import unittest
from unittest.mock import patch

from anchors import OUT, data, digest, load, request
from evidence import inputs
from links import LinkedGraph
from resolve import Resolver, anchor
from verified import details, verify


class CheckedTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = LinkedGraph(*inputs())
        cls.solver = Resolver(cls.g)
        cls.examples = {k: (q, src, r, old) for ds in ("v3", "challenge", "fresh")
                        for k, q, src, r, old in data(ds)}
        cls.anchors = {r["key"]: r["reading"] for r in load(OUT / "readings.jsonl")}

    def build(self, k, q=None):
        initial, src, reading, _ = self.examples[k]
        extra = self.anchors.get(digest(request(initial, src))) if not q else None
        q = q or initial
        card, used = self.solver.attach(q, src, reading, extra)
        return q, src, used, card

    def check(self, k, q=None):
        return verify(self.solver, *self.build(k, q))

    def test_unseen_verse_or_missing_name(self):
        _, src, _, _ = self.examples["V3_KIN_A01"]
        hit = dict(person="革舜", unit="exo.18.3")
        self.assertTrue(anchor(self.g, hit, src))
        self.assertIsNone(anchor(self.g, hit, []))
        self.assertIsNone(anchor(self.g, dict(hit, person="亞倫"), src))
        self.assertIsNone(anchor(self.g, dict(hit, unit="not.a.verse"), src))

    def test_conflict(self):
        q, src, used, c = self.build("V3_KIN_A01")
        with patch.dict(self.g.people[c["ids"][0]], kin_conflict=True):
            self.assertIsNone(anchor(self.g, dict(person="革舜", unit="exo.18.3"), src))
            self.assertIsNone(verify(self.solver, q, src, used, c)["answer"])

    def test_group_needs_second_member(self):
        for k, member in (("A01", "以利以謝"), ("A21", "亞比亞")):
            q, src, used, c = self.build("V3_KIN_" + k)
            self.assertIn(member, verify(self.solver, q, src, used, c)["answer"])
            c["member"] = c["ids"][1]
            self.assertIsNone(verify(self.solver, q, src, used, c)["answer"])

    def test_narrative(self):
        case = self.check("V3_KIN_A06")
        self.assertEqual(case["fields"]["target"], "亞比雅")
        self.assertIn("2ki.21.5", case["units"])
        self.assertNotIn("2ki.15.8", self.build("V3_KIN_A06")[-1]["full"])
        self.assertNotIn("以色列王", case["answer"])

    def test_unnamed_child(self):
        q, src, read, _ = self.examples["V3_KIN_A12"]
        fake = dict(first=dict(person="大衛", unit="2sa.12.24"),
                    second=dict(person="所羅門", unit="2sa.12.24"))
        card, _ = self.solver.attach(q, src, read, fake)
        self.assertFalse(card["full"])

    def test_cited_roles(self):
        q, src, read, c = self.build("V3_KIN_A02")
        self.assertEqual(c["status"], "quotes_only")
        self.assertEqual(verify(self.solver, q, src, read, c)["fields"]["tribe"], "以薩迦")
        with patch.dict(self.g.fathers, clear=True):
            self.assertIsNone(verify(self.solver, q, src, read, c)["answer"])

    def test_incomplete_cross_verse_evidence(self):
        q, src, read, c = self.build("V3_KIN_A15")
        self.assertIn("伯父或叔父", verify(self.solver, q, src, read, c)["answer"])
        broken = dict(c, units=[u for u in c["units"] if u != "1sa.4.20"])
        self.assertEqual(verify(self.solver, q, src, read, broken)["reason"], "unverified_path")

    def test_wrong_or_missing_daughter(self):
        self.assertIsNone(details(self.g, ["2ki.23.36"], "西布大", "撒督", ["daughter"]))
        self.assertIsNone(details(self.g, [], "西布大", "毗大雅", ["daughter"]))
        with patch.dict(self.g.verses, {"other": "他母親名叫西布大，是撒督的女兒。"}):
            self.assertIsNone(details(self.g, ["2ki.23.36", "other"], "西布大", "毗大雅", ["daughter"]))

    def test_supplementary_fields(self):
        result = self.check("V3_KIN_B13")
        self.assertEqual(result["fields"]["place"], ("魯瑪", True))
        self.assertEqual(result["fields"]["daughter"], "毗大雅")
        self.assertIn("推知", result["answer"])
        self.assertIn("烏西雅", self.check("V3_KIN_A24")["answer"])
        self.assertIn("耶路沙是撒督的女兒", self.check("V3_KIN_B19")["answer"])

    def test_unsupported_extra_questions_and_wrong_gloss(self):
        k = "V3_KIN_A10"
        q = self.examples[k][0]
        self.assertIn("寡婦", self.check(k)["answer"])
        for bad in (q + "她住在哪裏？", q.split("？")[0] + "？她幾歲？",
                    q.replace("祖母", "祖母（他母親的母親）"), q.replace("經文說她是甚麼身分", "是哪裏人")):
            self.assertIsNone(self.check(k, bad)["answer"], bad)

    def test_household(self):
        self.assertIn("兄弟", self.check("V3_KIN_B12")["answer"])
        self.assertIn("另一位妻子", self.check("V3_KIN_B14")["answer"])
        self.assertEqual(self.check("V3_KIN_B21")["fields"]["sibling"], "基連")
        self.assertGreater(len(self.g.by_name["以利亞撒"]), 1)

    def test_chapter_and_namesakes(self):
        self.assertIn("叔父", self.check("V3_KIN_A07")["answer"])
        q = self.examples["C03b"][0]
        self.assertEqual(self.check("C03b")["units"], ["1ch.8.37"])
        self.assertIsNone(self.check("C03b", q.replace("第8章", "第4章"))["answer"])
        self.assertIsNone(self.check("F02a")["answer"])
        self.assertEqual(self.check("C03a")["fields"]["target"], "拉法")

    def test_reversed_direction_and_cycles(self):
        q, src, used, card = self.build("C04b")
        self.assertIn("暗洗是耶羅罕的祖父", verify(self.solver, q, src, used, card)["answer"])
        self.assertIsNone(verify(self.solver, q, src, used, dict(card, kinds="UU"))["answer"])
        bad = deepcopy(card)
        bad["ids"][-1] = bad["ids"][0]
        self.assertIsNone(verify(self.solver, q, src, used, bad)["answer"])

    def test_no_unrelated_substitutions(self):
        n = 0
        for k, (_, _, _, old) in self.examples.items():
            if not old["keys"]:
                q, src, read, card = self.build(k)
                self.assertEqual(card["full"], old["cards"]["full"]["full"])
                self.assertIsNone(verify(self.solver, q, src, read, card)["answer"])
                n += 1
        self.assertEqual(n, 119)


if __name__ == "__main__":
    unittest.main()
