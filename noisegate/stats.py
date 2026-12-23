"""Small-sample statistics for regression gating.

Every function here is either exact (permutation, binomial) or an explicitly
documented approximation. Nothing assumes the central limit theorem, because
eval suites are small on purpose and the CLT does not hold at n=40.
"""
from __future__ import annotations

import math
import random
from typing import Iterable, Sequence

__all__ = [
    "mean",
    "sd",
    "wilson_interval",
    "paired_permutation_p",
    "mcnemar_exact_p",
    "bootstrap_ci",
    "mde_paired",
    "n_required",
    "power_at",
    "normal_ppf",
    "normal_cdf",
]


def mean(xs: Sequence[float]) -> float:
    xs = list(xs)
    if not xs:
        return float("nan")
    return sum(xs) / len(xs)


def sd(xs: Sequence[float]) -> float:
    """Sample standard deviation (ddof=1). Returns 0.0 for n<2."""
    xs = list(xs)
    n = len(xs)
    if n < 2:
        return 0.0
    m = mean(xs)
    return math.sqrt(sum((x - m) ** 2 for x in xs) / (n - 1))


def normal_cdf(x: float) -> float:
    return 0.5 * (1.0 + math.erf(x / math.sqrt(2.0)))


def normal_ppf(q: float) -> float:
    """Inverse standard normal CDF, Acklam's rational approximation.

    Accurate to about 1.15e-9 over (0,1), which is far beyond what a power
    calculation needs, and avoids a scipy dependency.
    """
    if not 0.0 < q < 1.0:
        raise ValueError("q must be in (0,1)")
    a = [-3.969683028665376e+01, 2.209460984245205e+02, -2.759285104469687e+02,
         1.383577518672690e+02, -3.066479806614716e+01, 2.506628277459239e+00]
    b = [-5.447609879822406e+01, 1.615858368580409e+02, -1.556989798598866e+02,
         6.680131188771972e+01, -1.328068155288572e+01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e+00,
         -2.549732539343734e+00, 4.374664141464968e+00, 2.938163982698783e+00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e+00,
         3.754408661907416e+00]
    plow, phigh = 0.02425, 1 - 0.02425
    if q < plow:
        qq = math.sqrt(-2 * math.log(q))
        return (((((c[0] * qq + c[1]) * qq + c[2]) * qq + c[3]) * qq + c[4]) * qq + c[5]) / \
               ((((d[0] * qq + d[1]) * qq + d[2]) * qq + d[3]) * qq + 1)
    if q > phigh:
        qq = math.sqrt(-2 * math.log(1 - q))
        return -(((((c[0] * qq + c[1]) * qq + c[2]) * qq + c[3]) * qq + c[4]) * qq + c[5]) / \
                ((((d[0] * qq + d[1]) * qq + d[2]) * qq + d[3]) * qq + 1)
    qq = q - 0.5
    r = qq * qq
    return (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * qq / \
           (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)


def wilson_interval(successes: float, n: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Wilson score interval for a proportion.

    Used only to show the reader how wide each accuracy estimate is. The gate
    itself uses the paired tests, which are far more sensitive because they
    look at per-case changes rather than two independent proportions.
    """
    if n <= 0:
        return (float("nan"), float("nan"))
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def paired_permutation_p(diffs: Sequence[float], n_perm: int = 20000,
                         seed: int = 20261223) -> float:
    """Two-sided paired permutation test on the mean per-case difference.

    Under the null the two configurations are exchangeable on each case, so
    each per-case difference is equally likely to have either sign. That is
    the whole assumption; there is no normality and no large-n requirement.
    """
    diffs = [float(d) for d in diffs]
    if not diffs:
        return float("nan")
    obs = abs(mean(diffs))
    if obs == 0.0:
        return 1.0
    rng = random.Random(seed)
    n = len(diffs)
    hits = 0
    for _ in range(n_perm):
        s = 0.0
        for d in diffs:
            if rng.random() < 0.5:
                s -= d
            else:
                s += d
        if abs(s / n) >= obs - 1e-12:
            hits += 1
    return (hits + 1) / (n_perm + 1)


def mcnemar_exact_p(baseline_only_pass: int, candidate_only_pass: int) -> float:
    """Exact two-sided McNemar test (binomial, p=0.5) on discordant pairs.

    The right test for a single deterministic run per configuration: only the
    cases that changed carry information.
    """
    b01, b10 = int(baseline_only_pass), int(candidate_only_pass)
    n = b01 + b10
    if n == 0:
        return 1.0
    k = min(b01, b10)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / (2.0 ** n)
    return min(1.0, 2.0 * tail)


def bootstrap_ci(diffs: Sequence[float], n_boot: int = 10000, alpha: float = 0.05,
                 seed: int = 20261223) -> tuple[float, float]:
    """Percentile bootstrap CI for the mean per-case difference."""
    diffs = [float(d) for d in diffs]
    if not diffs:
        return (float("nan"), float("nan"))
    rng = random.Random(seed)
    n = len(diffs)
    means = []
    for _ in range(n_boot):
        means.append(sum(diffs[rng.randrange(n)] for _ in range(n)) / n)
    means.sort()
    lo = means[int((alpha / 2) * n_boot)]
    hi = means[min(n_boot - 1, int((1 - alpha / 2) * n_boot))]
    return (lo, hi)


def power_at(effect: float, sd_diff: float, n: int, alpha: float = 0.05) -> float:
    """Power of a two-sided paired test to detect `effect` at `alpha`.

    Normal approximation on the paired difference. This is used only for the
    "could this suite see it" judgement and for planning; the reported p-value
    is always the permutation or exact test, never this.
    """
    if sd_diff <= 0 or n <= 0:
        return 1.0 if abs(effect) > 0 else alpha
    z = abs(effect) * math.sqrt(n) / sd_diff - normal_ppf(1 - alpha / 2)
    return normal_cdf(z)


def mde_paired(sd_diff: float, n: int, alpha: float = 0.05,
               power: float = 0.8) -> float:
    """Minimum detectable effect for a paired design, as an absolute proportion.

    The smallest true drop this suite would catch 80% of the time. Anything
    smaller is inside the blind spot, and a gate that reports "no regression"
    for a drop below this number is guessing.
    """
    if n <= 0:
        return float("nan")
    if sd_diff <= 0:
        return 0.0
    return (normal_ppf(1 - alpha / 2) + normal_ppf(power)) * sd_diff / math.sqrt(n)


def n_required(sd_diff: float, effect: float, alpha: float = 0.05,
               power: float = 0.8) -> int:
    """Cases needed to detect `effect` at the given power."""
    if effect <= 0:
        return 0
    if sd_diff <= 0:
        return 1
    z = normal_ppf(1 - alpha / 2) + normal_ppf(power)
    return int(math.ceil((z * sd_diff / effect) ** 2))
