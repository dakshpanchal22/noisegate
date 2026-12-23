#!/usr/bin/env python3
"""False-alarm rate against suite size, measured on real model output.

Nothing changes in this experiment. Every run comes from the same prompt, the
same model, the same machine, only different sampling seeds. Any "regression"
found here is a false alarm by construction.

For each suite size n we sample n cases, draw two disjoint runs per case, and
ask both gates the same question: did quality get worse?

  pass-count gate   any drop at all is a regression
  noisegate         exact McNemar on the discordant pairs, alpha 0.05
"""
from __future__ import annotations

import itertools
import json
import random
import sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from noisegate import stats  # noqa: E402


def load(path):
    run = json.loads(Path(path).read_text())
    by_case = defaultdict(dict)
    for rec in run["records"]:
        by_case[rec["case_id"]][rec["run"]] = bool(rec["passed"])
    return by_case


def main() -> int:
    by_case = load(sys.argv[1] if len(sys.argv) > 1 else "/tmp/noise.json")
    cases = [c for c, runs in by_case.items() if len(runs) >= 2]
    k = min(len(by_case[c]) for c in cases)
    rng = random.Random(20261223)
    sizes = [int(x) for x in (sys.argv[2].split(",") if len(sys.argv) > 2 else ["8", "12", "20", "32", "48"])]
    trials = 400
    print(f"{len(cases)} cases, {k} independent runs each at temperature 0.7, "
          f"{trials} resamples per size\n")
    print(f"{'n':>4} {'mean |delta|':>13} {'pass-count gate':>17} {'noisegate':>12} "
          f"{'MDE':>8}")
    out = []
    for n in sizes:
        if n > len(cases):
            continue
        naive = paired = 0
        deltas = []
        for _ in range(trials):
            subset = rng.sample(cases, n)
            b01 = b10 = 0
            acc_a = acc_b = 0
            for c in subset:
                a, b = rng.sample(range(k), 2)
                pa, pb = by_case[c][a], by_case[c][b]
                acc_a += pa
                acc_b += pb
                if pa and not pb:
                    b01 += 1
                elif pb and not pa:
                    b10 += 1
            delta = (acc_b - acc_a) / n
            deltas.append(delta)
            if delta < 0:
                naive += 1
            if stats.mcnemar_exact_p(b01, b10) < 0.05:
                paired += 1
        mean_abs = sum(abs(d) for d in deltas) / trials
        mde = stats.mde_paired(0.5, n)
        print(f"{n:>4} {mean_abs * 100:>12.1f}% {naive / trials * 100:>16.1f}% "
              f"{paired / trials * 100:>11.1f}% {mde * 100:>7.1f}%")
        out.append({"n": n, "mean_abs_delta": mean_abs,
                    "naive_false_alarm": naive / trials,
                    "noisegate_false_alarm": paired / trials, "mde": mde})
    tag = Path(sys.argv[1]).stem
    Path(f"docs/noise-floor-{tag}.json").write_text(json.dumps(out, indent=2))
    print(f"\nwrote docs/noise-floor-{tag}.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
