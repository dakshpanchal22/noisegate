import math
import random
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from noisegate import stats  # noqa: E402


class TestBasics(unittest.TestCase):
    def test_wilson_interval_contains_estimate(self):
        lo, hi = stats.wilson_interval(25, 48)
        self.assertLess(lo, 25 / 48)
        self.assertGreater(hi, 25 / 48)
        self.assertAlmostEqual(lo, 0.383, places=3)

    def test_mcnemar_matches_binomial(self):
        # 25 vs 0 discordant: two-sided exact p = 2 * (1/2)^25
        self.assertAlmostEqual(stats.mcnemar_exact_p(25, 0), 2 * 0.5 ** 25, places=12)
        # symmetric, and 1.0 when nothing changed
        self.assertEqual(stats.mcnemar_exact_p(5, 0), stats.mcnemar_exact_p(0, 5))
        self.assertEqual(stats.mcnemar_exact_p(0, 0), 1.0)

    def test_ppf_inverts_cdf(self):
        for q in (0.01, 0.025, 0.5, 0.8, 0.975, 0.999):
            self.assertAlmostEqual(stats.normal_cdf(stats.normal_ppf(q)), q, places=6)

    def test_sd_and_mean(self):
        self.assertAlmostEqual(stats.sd([1, 1, 1, 1]), 0.0)
        self.assertAlmostEqual(stats.sd([-1, 1]), math.sqrt(2))
        self.assertAlmostEqual(stats.mean([-1, 0, 1]), 0.0)


class TestCalibration(unittest.TestCase):
    """The numbers the tool prints have to behave the way it claims."""

    def test_null_false_positive_rate_near_alpha(self):
        rng = random.Random(1)
        rejects, trials = 0, 120
        for _ in range(trials):
            diffs = [rng.choice([0.0, 0.0, 0.0, 0.0, -1.0, 1.0]) for _ in range(48)]
            if stats.paired_permutation_p(diffs, n_perm=400) < 0.05:
                rejects += 1
        rate = rejects / trials
        self.assertLess(rate, 0.15, f"too many false positives: {rate}")

    def test_mde_gives_about_80_percent_power(self):
        rng = random.Random(2)
        sd, n = 0.5, 48
        mde = stats.mde_paired(sd, n, power=0.8)
        detected, trials = 0, 120
        for _ in range(trials):
            diffs = [rng.gauss(-mde, sd) for _ in range(n)]
            if stats.paired_permutation_p(diffs, n_perm=400) < 0.05:
                detected += 1
        power = detected / trials
        self.assertGreater(power, 0.6, f"underpowered: {power}")
        self.assertLess(power, 0.95, f"mde too conservative: {power}")

    def test_n_required_inverts_mde(self):
        for n in (20, 48, 200, 1000):
            mde = stats.mde_paired(0.5, n)
            self.assertLessEqual(abs(stats.n_required(0.5, mde) - n), 1)

    def test_bootstrap_ci_brackets_estimate(self):
        diffs = [-1.0] * 10 + [1.0] * 3 + [0.0] * 35
        lo, hi = stats.bootstrap_ci(diffs, n_boot=2000)
        self.assertLessEqual(lo, stats.mean(diffs))
        self.assertGreaterEqual(hi, stats.mean(diffs))


if __name__ == "__main__":
    unittest.main()
