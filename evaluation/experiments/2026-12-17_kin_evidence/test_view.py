"""Regression checks on the frozen local build. No service or model calls."""
import unittest

from evidence import EvidenceGraph, Family, inputs
from run import Grounded


class EvidenceView(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.raw = Family("original")
        cls.g = EvidenceGraph(*inputs())
        cls.solver = Grounded(cls.g)

    def test_same_name_kings_keep_separate_children(self):
        g = self.g
        for parent, king, son in [("e000595", "e000596", "e000601"), ("e000646", "e000608", "e000650")]:
            self.assertIn(parent, g.parents(king))
            self.assertIn(king, g.parents(son))
        self.assertIn("e000600", g.siblings("e000601"))
        self.assertNotIn("e000650", g.siblings("e000601"))
        self.assertNotIn("1ki.15.25", g.people["e000608"]["mention_units"])
        self.assertIn(("e000608", "e000601", "P"), self.raw.edges)
        self.assertNotIn(("e000608", "e000601", "P"), g.edges)

    def test_alias_has_corroborating_proof(self):
        g = self.g
        fathers = [p for p, _ in g.neighbors("e000651", "父")]
        self.assertEqual(len(fathers), 1)
        self.assertTrue({"烏西雅", "亞撒利雅"} <= set(g.people[fathers[0]]["surfaces"]))
        self.assertIn("2ch.26.1", g.identity[fathers[0]])
        self.assertNotEqual(g.rulers["A13"], g.rulers["A14"])

    def test_unknown_or_ambiguous_subject_has_no_conclusion(self):
        self.assertEqual(self.solver.render("亞希米勒的父親是誰？", [], None)["full"], "")
        self.assertEqual(self.solver.render("這個人的祖父是誰？", [], None)["full"], "")
        self.assertFalse(self.solver.render("挪亞造的方舟用了甚麼材料？", [], None)["full"])

    def test_path_allows_an_explicit_mother(self):
        graph = self.g
        # Multiple people are called Nadab. The specific mention is essential.
        self.assertFalse(self.solver.render("拿答的祖母是誰？", [], None)["full"])
        src = dict(start_key="1ki.15.25", content="**25** " + graph.verses["1ki.15.25"])
        card = self.solver.render("以色列王拿答的祖母是誰？", [src], None)
        self.assertEqual(card["names"], ["拿答", "耶羅波安", "洗魯阿"])
        self.assertIn("洗魯阿 是 拿答 的祖母", card["full"])
        for u in ("1ki.14.20", "1ki.11.26"):
            self.assertIn(graph.verses[u], card["quotes"])

    def test_no_father_claim_when_parent_role_is_unknown(self):
        card = self.solver.render("巴沙的父親是誰？", [], None)
        self.assertEqual(card["status"], "quotes_only")
        self.assertEqual(card["quotes"], card["full"])
        self.assertTrue(card["quotes"])
        self.assertFalse(card["terms"])

    def test_edges_and_proofs_keep_live_endpoints_and_source_units(self):
        g = self.g
        for (a, b, op), edge in g.edges.items():
            self.assertEqual((a, b, op), (edge.a, edge.b, edge.op))
            self.assertTrue(a in g.people and b in g.people and a != b and edge.units)
        for records in (g.identity, g.proof):
            for p, units in records.items():
                self.assertTrue(p in g.people and units and set(units) <= g.verses.keys())
        for unit_set in (r["units"] for r in g.changes):
            self.assertTrue(unit_set and set(unit_set) <= g.verses.keys())


if __name__ == "__main__":
    unittest.main()
