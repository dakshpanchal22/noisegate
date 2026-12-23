#!/usr/bin/env python3
"""Fixed-threshold gate versus the paired test: false alarms and power.

The sign rule (fail on any decrease) is easy to dismiss. The fair objection is
that real teams use a threshold: fail only if the score drops by at least tau
points. This script measures that rule properly, on the same generations and the
same resamples as the main experiment.

Two questions per cell:

  false alarm   nothing changed; how often does the gate fire?
  power         a real regression of size delta is present; how often does it fire?

The regression is injected, and we say so: a fixed number of cases that passed in
the baseline draw are flipped to fail in the candidate draw. That is the empirical
analogue of a system that has stopped handling a fraction of the cases it used to
handle, and it keeps the real per-case structure and the real seed noise.

Usage:
  python3 tools/threshold_study.py RUN.json 20,50,100,200,500
"""
from __future__ import annotations

import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from noisegate import stats  # noqa: E402

THRESHOLDS = [2, 5, 10, 15]
EFFECTS = [0, 5, 10, 20]      # points
TRIALS = 400
ALPHA = 0.05


def load(path):
    run = json.loads(Path(path).read_text())
    by_case = defaultdict(dict)
    for rec in run["records"]:
        by_case[rec["case_id"]][rec["run"]] = bool(rec["passed"])
    return by_case


def trial(by_case, cases, k, n, rng, effect_points):
    """One comparison: two disjoint runs per case, plus an injected effect.

    The effect is applied to the candidate run: exactly round(effect*n) cases
    that passed in the candidate are flipped to fail. Cases that also passed in
    the baseline become discordant pass->fail, which is what a degrading system
    produces. Flipping after the draw, rather than perturbing probabilities, keeps
    the real per-case structure and makes the true effect exactly known.
    """
    pairs = []
    for c in cases:
        a, b = rng.sample(range(k), 2)
        pairs.append([by_case[c][a], by_case[c][b]])

    flips = int(round(effect_points / 100.0 * n))
    if flips:
        # prefer cases that passed in both, so the flip is a pass->fail change
        both = [i for i, (pa, pb) in enumerate(pairs) if pa and pb]
        only_b = [i for i, (pa, pb) in enumerate(pairs) if pb and not pa]
        pool = both + only_b
        rng.shuffle(pool)
        for i in pool[:flips]:
            pairs[i][1] = False

    acc_a = sum(1 for pa, _ in pairs if pa)
    acc_b = sum(1 for _, pb in pairs if pb)
    b01 = sum(1 for pa, pb in pairs if pa and not pb)
    b10 = sum(1 for pa, pb in pairs if pb and not pa)
    return (acc_b - acc_a) / n, b01, b10


def main() -> int:
    path = sys.argv[1] if len(sys.argv) > 1 else "examples/support-triage-500/runs/noise-floor.json"
    sizes = [int(x) for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else ["20", "50", "100", "200", "500"])]
    by_case = load(path)
    cases_all = [c for c, r in by_case.items() if len(r) >= 2]
    k = min(len(by_case[c]) for c in cases_all)
    rng = random.Random(20261223)

    out = {"n_runs_per_case": k, "cases": len(cases_all), "trials": TRIALS,
           "thresholds": THRESHOLDS, "effects": EFFECTS, "rows": []}

    print(f"{len(cases_all)} cases, k={k}, {TRIALS} trials per cell\n")
    for n in sizes:
        if n > len(cases_all):
            continue
        for eff in EFFECTS:
            fa = {t: 0 for t in THRESHOLDS}
            paired = 0
            deltas = []
            for _ in range(TRIALS):
                subset = rng.sample(cases_all, n)
                delta, b01, b10 = trial(by_case, subset, k, n, rng, eff)
                deltas.append(delta)
                for t in THRESHOLDS:
                    if delta < -t / 100.0:
                        fa[t] += 1
                if stats.mcnemar_exact_p(b01, b10) < ALPHA and delta < 0:
                    paired += 1
            row = {"n": n, "effect": eff,
                   "mean_abs_delta": sum(abs(d) for d in deltas) / TRIALS,
                   "threshold_fire": {str(t): fa[t] / TRIALS for t in THRESHOLDS},
                   "paired_fire": paired / TRIALS}
            out["rows"].append(row)
            cells = "  ".join(f"tau={t:>2}: {row['threshold_fire'][str(t)]*100:5.1f}%" for t in THRESHOLDS)
            print(f"n={n:>3} effect={eff:>2}  {cells}   paired: {row['paired_fire']*100:5.1f}%")

    Path("docs/threshold-study.json").write_text(json.dumps(out, indent=2))
    print("\nwrote docs/threshold-study.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
