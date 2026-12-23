import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noisegate import checks  # noqa: E402


class TestChecks(unittest.TestCase):
    def test_json_tolerates_a_fence(self):
        ok, score, _ = checks.check(
            {"type": "json", "required": {"intent": "billing", "order_id": "ORD-1"}},
            'Sure!\n```json\n{"intent": "billing", "order_id": "ORD-1"}\n```')
        self.assertTrue(ok)

    def test_json_reports_the_wrong_field(self):
        ok, _, reason = checks.check(
            {"type": "json", "required": {"intent": "billing"}},
            '{"intent": "technical"}')
        self.assertFalse(ok)
        self.assertIn("intent", reason)

    def test_label_is_strict_but_punctuation_tolerant(self):
        self.assertTrue(checks.check({"type": "label", "expected": "billing"}, "Billing.")[0])
        self.assertFalse(checks.check({"type": "label", "expected": "billing"},
                                      "The intent is billing")[0])

    def test_number_tolerance(self):
        self.assertTrue(checks.check({"type": "number", "expected": 1240.5,
                                      "tolerance": 0.01}, "total: 1,240.50")[0])
        self.assertFalse(checks.check({"type": "number", "expected": 1240.5},
                                      "total: 1241")[0])

    def test_rubric_partial_credit(self):
        ok, score, _ = checks.check({"type": "rubric", "threshold": 0.5,
                                     "items": [{"pattern": "refund"}, {"pattern": "3-5 days"}]},
                                    "we will refund you")
        self.assertTrue(ok)
        self.assertAlmostEqual(score, 0.5)

    def test_exact_normalizes_whitespace(self):
        self.assertTrue(checks.check({"type": "exact", "expected": "hello  world"},
                                     "hello world")[0])

    def test_broken_check_does_not_raise(self):
        ok, score, reason = checks.check({"type": "regex", "pattern": "("}, "x")
        self.assertFalse(ok)
        self.assertIn("check raised", reason)


if __name__ == "__main__":
    unittest.main()
