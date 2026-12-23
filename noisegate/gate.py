"""The gate: decide whether a drop is real.

This is the part that does not exist in the tools this one is meant to replace.
They compare pass counts and call any decrease a regression. That is a coin
flip dressed as a verdict when the suite has forty cases.

Three states, and the third one is the point:

  REGRESSION      the drop survives a paired test at the stated alpha
  NO REGRESSION   no significant drop, and the suite was large enough to have
                  seen a drop of the size observed
  INCONCLUSIVE    the drop is real-looking but smaller than this suite can
                  resolve. The honest answer is "I cannot tell", not "pass".

A gate that can only say pass or fail will always say one of them, and on a
small suite it will be wrong often enough that people learn to ignore it.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field

from . import stats

ALPHA = 0.05


def _fmt_p(p: float) -> str:
    """Never print 0.0000 for a p-value that is merely very small."""
    return "<0.0001" if p < 0.0001 else f"{p:.4f}"
POWER = 0.8


@dataclass
class CaseResult:
    case_id: str
    baseline_rate: float
    candidate_rate: float
    baseline_runs: int
    candidate_runs: int
    baseline_reason: str = ""
    candidate_reason: str = ""
    candidate_output: str = ""
    flaky: bool = False

    @property
    def diff(self) -> float:
        return self.candidate_rate - self.baseline_rate


@dataclass
class GateResult:
    suite: str
    baseline_id: str
    candidate_id: str
    n_cases: int
    baseline_repeats: int
    candidate_repeats: int
    baseline_accuracy: float
    candidate_accuracy: float
    delta: float
    ci_low: float
    ci_high: float
    p_value: float
    test: str
    test_detail: str
    sd_diff: float
    mde: float
    power_at_observed: float
    verdict: str
    verdict_reason: str
    alpha: float
    power_target: float
    min_effect_points: float = 0.0
    cases: list[CaseResult] = field(default_factory=list)
    flaky_cases: list[str] = field(default_factory=list)
    regressed: list[CaseResult] = field(default_factory=list)
    fixed: list[CaseResult] = field(default_factory=list)
    unchanged_fail: list[CaseResult] = field(default_factory=list)
    baseline_latency_ms: float = 0.0
    candidate_latency_ms: float = 0.0
    missing: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    @property
    def naive_would_fail(self) -> bool:
        """What a pass-count comparison would have concluded: any drop fails."""
        return self.delta < 0

    @property
    def discordant(self) -> int:
        return len(self.regressed) + len(self.fixed)


def _rates(run: dict) -> tuple[dict[str, float], dict[str, int], dict[str, dict]]:
    by_case: dict[str, list[dict]] = {}
    for rec in run["records"]:
        by_case.setdefault(rec["case_id"], []).append(rec)
    rates, counts, reps = {}, {}, {}
    for cid, recs in by_case.items():
        recs.sort(key=lambda r: r["run"])
        rates[cid] = sum(1 for r in recs if r["passed"]) / len(recs)
        counts[cid] = len(recs)
        reps[cid] = recs
    return rates, counts, reps


def compare(baseline: dict, candidate: dict, *, alpha: float = ALPHA,
            power: float = POWER, min_effect_points: float = 5.0) -> GateResult:
    br, bc, brep = _rates(baseline)
    cr, cc, crep = _rates(candidate)

    shared = [cid for cid in br if cid in cr]
    missing = [cid for cid in br if cid not in cr] + [cid for cid in cr if cid not in br]
    if not shared:
        raise ValueError("the two runs share no case ids; did you compare the right files?")

    cases: list[CaseResult] = []
    for cid in shared:
        b_recs, c_recs = brep[cid], crep[cid]
        flaky = (0.0 < br[cid] < 1.0) or (0.0 < cr[cid] < 1.0)
        cases.append(CaseResult(
            case_id=cid,
            baseline_rate=br[cid], candidate_rate=cr[cid],
            baseline_runs=len(b_recs), candidate_runs=len(c_recs),
            baseline_reason=b_recs[0].get("reason", ""),
            candidate_reason=c_recs[0].get("reason", ""),
            candidate_output=c_recs[0].get("output", ""),
            flaky=flaky,
        ))

    diffs = [c.diff for c in cases]
    n = len(cases)
    b_acc = sum(c.baseline_rate for c in cases) / n
    c_acc = sum(c.candidate_rate for c in cases) / n
    delta = c_acc - b_acc
    sd_diff = stats.sd(diffs)
    ci_low, ci_high = stats.bootstrap_ci(diffs, alpha=alpha)
    mde = stats.mde_paired(sd_diff, n, alpha=alpha, power=power)
    power_obs = stats.power_at(abs(delta), sd_diff, n, alpha=alpha) if delta else alpha

    single_run = all(c.baseline_runs == 1 and c.candidate_runs == 1 for c in cases)

    regressed = [c for c in cases if c.baseline_rate > c.candidate_rate]
    fixed = [c for c in cases if c.baseline_rate < c.candidate_rate]
    unchanged_fail = [c for c in cases if c.baseline_rate == 0.0 and c.candidate_rate == 0.0]

    if single_run:
        b01 = sum(1 for c in cases if c.baseline_rate == 1.0 and c.candidate_rate == 0.0)
        b10 = sum(1 for c in cases if c.baseline_rate == 0.0 and c.candidate_rate == 1.0)
        p = stats.mcnemar_exact_p(b01, b10)
        test = "McNemar exact"
        test_detail = f"{b01} pass->fail, {b10} fail->pass, {b01 + b10} discordant of {n}"
    else:
        p = stats.paired_permutation_p(diffs)
        test = "paired permutation"
        test_detail = f"{len(regressed)} cases worse, {len(fixed)} better, {n} cases"

    # --- the verdict -------------------------------------------------------
    threshold = min_effect_points / 100.0
    if delta >= 0:
        verdict = "no_regression"
        if delta == 0:
            verdict_reason = "candidate scored exactly the same"
        elif p < alpha:
            verdict_reason = (f"candidate scored {delta * 100:.1f} points higher and the gain "
                              f"is larger than noise (p={_fmt_p(p)})")
        else:
            verdict_reason = (f"candidate scored {delta * 100:.1f} points higher, but on "
                              f"{n} cases that gain is not significant (p={_fmt_p(p)}); it may "
                              f"be noise")
    elif abs(delta) < threshold:
        verdict = "no_regression"
        verdict_reason = (f"drop of {abs(delta) * 100:.1f} points is smaller than the "
                          f"{min_effect_points:.1f} point threshold this gate was asked to "
                          f"care about")
    elif p < alpha:
        verdict = "regression"
        verdict_reason = (f"drop of {abs(delta) * 100:.1f} points is larger than this suite's "
                          f"noise (p={_fmt_p(p)})")
    elif abs(delta) < mde:
        verdict = "inconclusive"
        verdict_reason = (f"drop of {abs(delta) * 100:.1f} points matters, but this suite can "
                          f"only resolve drops of {mde * 100:.1f} points or larger at "
                          f"{int(power * 100)}% power, so it cannot tell noise from a real "
                          f"loss of that size")
    else:
        verdict = "no_regression"
        verdict_reason = (f"drop of {abs(delta) * 100:.1f} points is large enough for this "
                          f"suite to have caught ({mde * 100:.1f} points) and is not "
                          f"significant (p={_fmt_p(p)})")

    warnings: list[str] = []
    if n < 20:
        warnings.append(f"only {n} cases; almost nothing below a very large drop is resolvable")
    flaky = [c.case_id for c in cases if c.flaky]
    if flaky:
        warnings.append(f"{len(flaky)} cases changed between repeats of the same configuration")

    def _lat(run: dict) -> float:
        vals = [r.get("latency_ms", 0.0) for r in run["records"] if not r.get("error")]
        return statistics.median(vals) if vals else 0.0

    return GateResult(
        suite=baseline.get("suite", ""),
        baseline_id=str(baseline.get("config", {}).get("id", "baseline")),
        candidate_id=str(candidate.get("config", {}).get("id", "candidate")),
        n_cases=n,
        baseline_repeats=max(c.baseline_runs for c in cases),
        candidate_repeats=max(c.candidate_runs for c in cases),
        baseline_accuracy=b_acc, candidate_accuracy=c_acc, delta=delta,
        ci_low=ci_low, ci_high=ci_high, p_value=p, test=test, test_detail=test_detail,
        sd_diff=sd_diff, mde=mde, power_at_observed=power_obs,
        verdict=verdict, verdict_reason=verdict_reason,
        alpha=alpha, power_target=power, min_effect_points=min_effect_points,
        cases=cases, flaky_cases=flaky, regressed=regressed, fixed=fixed,
        unchanged_fail=unchanged_fail, missing=missing, warnings=warnings,
        baseline_latency_ms=_lat(baseline), candidate_latency_ms=_lat(candidate),
    )


def to_dict(g: GateResult) -> dict:
    return {
        "suite": g.suite,
        "baseline": g.baseline_id,
        "candidate": g.candidate_id,
        "n_cases": g.n_cases,
        "repeats": {"baseline": g.baseline_repeats, "candidate": g.candidate_repeats},
        "accuracy": {"baseline": g.baseline_accuracy, "candidate": g.candidate_accuracy},
        "delta": g.delta,
        "delta_ci95": [g.ci_low, g.ci_high],
        "p_value": g.p_value,
        "test": g.test,
        "test_detail": g.test_detail,
        "sd_diff": g.sd_diff,
        "mde": g.mde,
        "power_at_observed": g.power_at_observed,
        "alpha": g.alpha,
        "min_effect_points": g.min_effect_points,
        "power_target": g.power_target,
        "verdict": g.verdict,
        "verdict_reason": g.verdict_reason,
        "regressed": [c.case_id for c in g.regressed],
        "fixed": [c.case_id for c in g.fixed],
        "flaky": g.flaky_cases,
        "missing": g.missing,
        "warnings": g.warnings,
        "latency_ms_median": {"baseline": g.baseline_latency_ms,
                              "candidate": g.candidate_latency_ms},
        "cases": [{
            "case_id": c.case_id,
            "baseline_rate": c.baseline_rate,
            "candidate_rate": c.candidate_rate,
            "candidate_reason": c.candidate_reason,
        } for c in g.cases],
    }
