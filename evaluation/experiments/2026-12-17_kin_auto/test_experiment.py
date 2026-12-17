"""Regression checks against graph@46c0eefacbf2. No database or model calls."""
import unittest

from direction import infer
from family import Family
from reader import relevant
from solve import Solver, describe, specific


class TestFamily(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.g = Family()
        cls.solver = Solver(cls.g)

    def test_kings(self):
        g = self.g
        for parent, king, son in [("e000595", "e000596", "e000601"),
                                  ("e000646", "e000608", "e000650")]:
            self.assertIn((parent, king, "P"), g.edges)
            self.assertIn((king, son, "P"), g.edges)
        self.assertIn("e000600", g.siblings("e000601"))
        self.assertNotIn("e000650", g.siblings("e000601"))
        self.assertNotIn("1ki.15.25", g.people["e000608"]["mention_units"])

    def test_different_people_with_one_name(self):
        g = self.g
        older, younger = "e000466", "e000509"
        self.assertEqual(g.name(older), g.name(younger))
        nodes, _, kinds = g.paths(younger, older)[0]
        self.assertEqual(describe(g, nodes, kinds), "祖父")
        self.assertFalse(self.solver.resolve(g.name(older), "", g.name(older), []))

    def test_direction(self):
        g = self.g
        nodes, _, kinds = g.paths("e000133", "e000098")[0]
        self.assertEqual(describe(g, nodes, kinds), "外曾祖父（母親的祖父）")
        self.assertNotIn("e000099", dict(g.neighbors("e000120", "父")))
        nodes, _, kinds = g.paths("e000121", "e000110")[0]
        self.assertIn("長幼未定", describe(g, nodes, kinds))

    def test_unsupported_anchor(self):
        self.assertEqual([], self.solver.resolve("洗魯阿", "1:2", "他的母親叫甚麼？", []))
        self.assertEqual("", self.solver.render("他的祖父是誰？", [], None)["full"])

    def test_kin_gate(self):
        self.assertTrue(specific("甲是乙的甚麼人？"))
        self.assertTrue(relevant("兩個人的父親是不是同一個人？"))
        self.assertFalse(specific("兩個人的父親是不是同一個人？"))
        self.assertFalse(relevant("誰說「我的父親」？"))

    def test_proof_and_inference(self):
        g = Family("original")
        nodes = ["e001052", "e001053", "e001054"]
        self.assertEqual(describe(g, nodes, "UU"), "祖父母或外祖父母")
        old = g.sex.copy()
        tags = infer(g)
        self.assertTrue(set(old).isdisjoint(tags))
        for p, (_, units) in tags.items():
            self.assertTrue(units)
            self.assertTrue(set(units) <= set(g.people[p]["mention_units"]))
        self.assertEqual(describe(g, nodes, "UU"), "祖父")
        self.assertIn("1ch.6.45", g.proof[nodes[-1]])
        self.assertEqual(infer(g), {})

    def test_two_father_candidates_after_inference(self):
        # Avoid silently choosing one of two possible aliases in a father lookup.
        g = Family()
        infer(g)
        self.assertEqual({g.name(pid) for pid, _ in g.neighbors("e000651", "父")},
                         {"烏西雅", "亞撒利雅"})
        result = Solver(g).render("約坦的父親是誰？", [], None)
        self.assertFalse(result["full"])


if __name__ == "__main__":
    unittest.main()
