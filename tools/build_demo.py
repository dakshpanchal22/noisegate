#!/usr/bin/env python3
"""Rebuild docs/index.html from the committed run files.

No model, no network, no key: the page is a pure function of the JSON in
examples/support-triage/runs, so anyone can regenerate it and check it.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from noisegate import gate, report, runner  # noqa: E402

RUNS = ROOT / "examples/support-triage/runs"

INTRO = """
<p class="dim">A regression gate for LLM apps that separates a real drop from noise,
and tells you when your suite is too small to know the difference.</p>

<p>Three comparisons below, all produced by the same tool on the same 48 hand-written
support-triage cases, against <code>Qwen2.5-0.5B-Instruct</code> running under
<code>llama.cpp</code> on one CPU core. No API key, no account, no network at run time.</p>

<p>The second one is the point. Same prompt, same model, same machine, only a different
sampling seed, and the score fell 8.3 points. Nothing changed.</p>
"""


def main() -> int:
    pairs = [
        ("baseline.json", "candidate-terse.json"),
        ("calibration-a.json", "calibration-b.json"),
        ("baseline.json", "candidate-nodefs.json"),
    ]
    results = []
    for b, c in pairs:
        results.append(gate.compare(runner.load_run(str(RUNS / b)),
                                    runner.load_run(str(RUNS / c))))
    html = report.render_html_page(results, title="noisegate - regression gate for LLM apps",
                                   intro_html=INTRO)
    out = ROOT / "docs/index.html"
    out.write_text(html, encoding="utf-8")
    (ROOT / "docs/demo.json").write_text(
        json.dumps([gate.to_dict(r) for r in results], indent=2), encoding="utf-8")
    print(f"wrote {out} ({len(html)} bytes)")
    for r in results:
        print(f"  {r.baseline_id} -> {r.candidate_id}: {r.verdict} "
              f"({r.delta * 100:+.1f} pts, p={r.p_value:.4f})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
