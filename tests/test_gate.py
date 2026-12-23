import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noisegate import gate  # noqa: E402


def make_run(case_ids, passed_map, cfg_id="x"):
    records = []
    for cid in case_ids:
        records.append({"case_id": cid, "run": 0, "output": "", "passed": passed_map[cid],
                        "score": 1.0 if passed_map[cid] else 0.0, "reason": "",
                        "latency_ms": 1.0, "error": None, "tags": []})
    return {"noisegate_run": 1, "suite": "s", "config": {"id": cfg_id}, "records": records,
            "repeats": 1}


class TestVerdicts(unittest.TestCase):
    def test_clear_regression(self):
        ids = [f"c{i}" for i in range(48)]
        base = {c: True for c in ids}
        cand = {c: (i >= 25) for i, c in enumerate(ids)}
        r = gate.compare(make_run(ids, base, "a"), make_run(ids, cand, "b"))
        self.assertEqual(r.verdict, "regression")
        self.assertLess(r.p_value, 0.001)
        self.assertAlmostEqual(r.delta, -25 / 48)

    def test_small_drop_is_inconclusive(self):
        ids = [f"c{i}" for i in range(48)]
        base = {c: True for c in ids}
        cand = {c: (i >= 3) for i, c in enumerate(ids)}   # 3 cases worse of 48
        r = gate.compare(make_run(ids, base, "a"), make_run(ids, cand, "b"),
                         min_effect_points=2.0)
        self.assertEqual(r.verdict, "inconclusive")

    def test_drop_below_threshold_is_not_a_regression(self):
        ids = [f"c{i}" for i in range(48)]
        base = {c: True for c in ids}
        cand = {c: (i >= 1) for i, c in enumerate(ids)}   # one case worse
        r = gate.compare(make_run(ids, base, "a"), make_run(ids, cand, "b"),
                         min_effect_points=5.0)
        self.assertEqual(r.verdict, "no_regression")
        self.assertTrue(r.naive_would_fail)

    def test_identical_runs(self):
        ids = [f"c{i}" for i in range(20)]
        m = {c: True for c in ids}
        r = gate.compare(make_run(ids, m, "a"), make_run(ids, m, "a"))
        self.assertEqual(r.verdict, "no_regression")
        self.assertEqual(r.p_value, 1.0)

    def test_unequal_case_sets_raise(self):
        with self.assertRaises(ValueError):
            gate.compare(make_run(["a"], {"a": True}), make_run(["b"], {"b": True}))


if __name__ == "__main__":
    unittest.main()
