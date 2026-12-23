"""Rendering a gate result.

Text for a terminal, Markdown for a pull request, JSON for another program,
HTML for a page someone will actually read. All four are generated from the
same GateResult, so they cannot disagree with each other.
"""
from __future__ import annotations

import html
import json
from .gate import GateResult, to_dict
from . import stats

VERSION = "0.1.0"

_VERDICT_LABEL = {
    "regression": "REGRESSION",
    "no_regression": "NO REGRESSION",
    "inconclusive": "INCONCLUSIVE",
}


def _pct(x: float) -> str:
    return f"{x * 100:.1f}%"


def _pts(x: float) -> str:
    return f"{x * 100:+.1f}"


def _ci(g: GateResult) -> str:
    return f"{_pts(g.ci_low)} to {_pts(g.ci_high)}"


def _p(p: float) -> str:
    if p < 0.0001:
        return "<0.0001"
    return f"{p:.4f}"


def render_text(g: GateResult, *, color: bool = False) -> str:
    lines: list[str] = []
    w = 78
    lines.append(f"noisegate {VERSION}   suite {g.suite}   {g.n_cases} cases")
    lines.append("")
    b_lo, b_hi = stats.wilson_interval(g.baseline_accuracy * g.n_cases, g.n_cases)
    c_lo, c_hi = stats.wilson_interval(g.candidate_accuracy * g.n_cases, g.n_cases)
    lines.append(f"  {'baseline':<10} {g.baseline_id:<20} {_pct(g.baseline_accuracy):>7}"
                 f"   95% CI {_pct(b_lo)}-{_pct(b_hi):<7} x{g.baseline_repeats}")
    lines.append(f"  {'candidate':<10} {g.candidate_id:<20} {_pct(g.candidate_accuracy):>7}"
                 f"   95% CI {_pct(c_lo)}-{_pct(c_hi):<7} x{g.candidate_repeats}")
    lines.append("")
    lines.append(f"  {'delta':<10} {_pts(g.delta)} points"
                 f"      bootstrap 95% CI {_ci(g)}")
    lines.append(f"  {'test':<10} {g.test:<20} {g.test_detail}")
    lines.append(f"  {'p':<10} {_p(g.p_value)}   (alpha {g.alpha})")
    lines.append(f"  {'power':<10} this suite resolves drops of {_pct(g.mde)} or larger "
                 f"at {int(g.power_target * 100)}% power")
    lines.append("")
    lines.append("-" * w)
    lines.append(f"  VERDICT   {_VERDICT_LABEL[g.verdict]}")
    for chunk in _wrap(g.verdict_reason, w - 12):
        lines.append(f"            {chunk}")
    if g.naive_would_fail and g.verdict != "regression":
        lines.append("")
        for chunk in _wrap("a pass-count gate would have failed this build: the score did go "
                           "down. it is not a regression you can act on.", w - 12):
            lines.append(f"            {chunk}")
    lines.append("-" * w)

    if g.regressed:
        lines.append("")
        lines.append(f"  regressed ({len(g.regressed)})")
        for c in sorted(g.regressed, key=lambda c: c.diff)[:20]:
            detail = c.candidate_reason[:60]
            lines.append(f"    {c.case_id:<16} {_pct(c.baseline_rate)} -> {_pct(c.candidate_rate)}"
                         f"   {detail}")
        if len(g.regressed) > 20:
            lines.append(f"    ... and {len(g.regressed) - 20} more")
    if g.fixed:
        lines.append("")
        lines.append(f"  fixed ({len(g.fixed)})")
        for c in sorted(g.fixed, key=lambda c: -c.diff)[:10]:
            lines.append(f"    {c.case_id:<16} {_pct(c.baseline_rate)} -> {_pct(c.candidate_rate)}")
    if g.flaky_cases:
        lines.append("")
        lines.append(f"  flaky ({len(g.flaky_cases)}) - these changed between repeats of the "
                     f"same configuration")
        lines.append("    " + ", ".join(g.flaky_cases[:12]))
    if g.warnings:
        lines.append("")
        for wmsg in g.warnings:
            lines.append(f"  note: {wmsg}")
    if g.baseline_latency_ms and g.candidate_latency_ms:
        lines.append("")
        lines.append(f"  latency median  {g.baseline_latency_ms:.0f} ms -> "
                     f"{g.candidate_latency_ms:.0f} ms per case")
    lines.append("")
    lines.append("  What this does not measure: anything your cases do not ask for.")
    lines.append("  A pass means the stated check passed, not that the answer is good.")
    return "\n".join(lines)


def _wrap(text: str, width: int) -> list[str]:
    words, out, cur = text.split(), [], ""
    for word in words:
        if len(cur) + len(word) + 1 > width:
            out.append(cur)
            cur = word
        else:
            cur = f"{cur} {word}".strip()
    if cur:
        out.append(cur)
    return out


def render_markdown(g: GateResult) -> str:
    b_lo, b_hi = stats.wilson_interval(g.baseline_accuracy * g.n_cases, g.n_cases)
    c_lo, c_hi = stats.wilson_interval(g.candidate_accuracy * g.n_cases, g.n_cases)
    rows = [
        f"## noisegate: {_VERDICT_LABEL[g.verdict]}",
        "",
        f"**{g.suite}** · {g.n_cases} cases · alpha {g.alpha} · "
        f"power target {int(g.power_target * 100)}%",
        "",
        g.verdict_reason,
        "",
        "| | config | accuracy | 95% CI | repeats |",
        "| --- | --- | --- | --- | --- |",
        f"| baseline | `{g.baseline_id}` | {_pct(g.baseline_accuracy)} | "
        f"{_pct(b_lo)}-{_pct(b_hi)} | {g.baseline_repeats} |",
        f"| candidate | `{g.candidate_id}` | {_pct(g.candidate_accuracy)} | "
        f"{_pct(c_lo)}-{_pct(c_hi)} | {g.candidate_repeats} |",
        "",
        f"- delta **{_pts(g.delta)} points**, bootstrap 95% CI {_ci(g)}",
        f"- {g.test}: {g.test_detail}, p = {_p(g.p_value)}",
        f"- minimum detectable effect at this suite size: **{_pct(g.mde)}**",
        "",
    ]
    if g.regressed:
        rows += [f"<details><summary>Regressed cases ({len(g.regressed)})</summary>", "",
                 "| case | baseline | candidate | reason |", "| --- | --- | --- | --- |"]
        for c in sorted(g.regressed, key=lambda c: c.diff):
            rows.append(f"| `{c.case_id}` | {_pct(c.baseline_rate)} | {_pct(c.candidate_rate)} "
                        f"| {c.candidate_reason.replace('|', '/')[:80]} |")
        rows += ["", "</details>", ""]
    if g.flaky_cases:
        rows.append(f"Flaky cases (changed between repeats of the same config): "
                    f"{', '.join('`' + c + '`' for c in g.flaky_cases)}")
        rows.append("")
    rows.append("_A pass means the case's own check passed. This tool does not judge "
                "anything your cases do not ask for._")
    return "\n".join(rows)


def render_json(g: GateResult) -> str:
    return json.dumps(to_dict(g), indent=2)


def _case_rows(g: GateResult, limit: int = 60) -> str:
    rows = []
    for c in sorted(g.cases, key=lambda c: (c.diff, c.case_id))[:limit]:
        cls = "bad" if c.diff < 0 else ("good" if c.diff > 0 else "same")
        rows.append(
            f"<tr class='{cls}'><td><code>{html.escape(c.case_id)}</code></td>"
            f"<td>{_pct(c.baseline_rate)}</td><td>{_pct(c.candidate_rate)}</td>"
            f"<td>{html.escape(c.candidate_reason)[:120]}</td></tr>")
    return "".join(rows)


def _verdict_block(g: GateResult) -> str:
    cls = {"regression": "bad", "no_regression": "good", "inconclusive": "warn"}[g.verdict]
    naive = ""
    if g.naive_would_fail and g.verdict != "regression":
        naive = ("<p class='naive'>A pass-count comparison fails this build: the score did go "
                 "down. It is not a regression anyone can act on.</p>")
    return f"""<div class="verdict {cls}">
  <div class="big">{_VERDICT_LABEL[g.verdict]}</div>
  <p>{html.escape(g.verdict_reason)}</p>{naive}
</div>"""


def _kv_block(g: GateResult) -> str:
    return f"""<div class="kv">
  <div>baseline</div><div><code>{html.escape(g.baseline_id)}</code> &nbsp; {_pct(g.baseline_accuracy)}</div>
  <div>candidate</div><div><code>{html.escape(g.candidate_id)}</code> &nbsp; {_pct(g.candidate_accuracy)}</div>
  <div>delta</div><div>{_pts(g.delta)} points, bootstrap 95% CI {_ci(g)}</div>
  <div>test</div><div>{html.escape(g.test)}: {html.escape(g.test_detail)}, p = {_p(g.p_value)}</div>
  <div>blind spot</div><div>this suite resolves drops of {_pct(g.mde)} or larger at {int(g.power_target*100)}% power</div>
</div>"""


def render_html_page(results: list[GateResult], *, title: str = "noisegate",
                     intro_html: str = "") -> str:
    """One self-contained page for the live demo: any number of comparisons."""
    sections = []
    for g in results:
        sections.append(f"""<h2>{html.escape(g.suite)}: {html.escape(g.baseline_id)} vs {html.escape(g.candidate_id)}</h2>
{_verdict_block(g)}
{_kv_block(g)}
<details><summary>cases ({g.n_cases})</summary>
<table><thead><tr><th>case</th><th>baseline</th><th>candidate</th><th>candidate result</th></tr></thead>
<tbody>{_case_rows(g)}</tbody></table></details>""")
    payload = json.dumps([to_dict(g) for g in results], ensure_ascii=False)
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(title)}</title>
<style>
:root {{ --bg:#0f1115; --fg:#e6e6e6; --dim:#9aa0a6; --line:#242832;
        --bad:#e5484d; --good:#30a46c; --warn:#f5a524; --acc:#6e9ef7; }}
* {{ box-sizing:border-box }}
body {{ margin:0; background:var(--bg); color:var(--fg);
       font:15px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace; }}
main {{ max-width:880px; margin:0 auto; padding:36px 20px 90px }}
h1 {{ font-size:22px; margin:0 0 6px; letter-spacing:.02em }}
h2 {{ font-size:14px; margin:40px 0 12px; color:var(--dim); font-weight:600;
      text-transform:uppercase; letter-spacing:.1em; border-top:1px solid var(--line); padding-top:22px }}
p {{ margin:10px 0 }}
code {{ background:#1a1e26; padding:1px 5px; border-radius:4px; font-size:13px }}
.dim {{ color:var(--dim) }}
.verdict {{ border:1px solid var(--line); border-left:4px solid var(--acc);
           padding:16px 18px; border-radius:6px; margin:16px 0; background:#141821 }}
.verdict.bad {{ border-left-color:var(--bad) }}
.verdict.good {{ border-left-color:var(--good) }}
.verdict.warn {{ border-left-color:var(--warn) }}
.verdict .big {{ font-size:21px; font-weight:700; letter-spacing:.04em }}
.verdict.bad .big {{ color:var(--bad) }}
.verdict.good .big {{ color:var(--good) }}
.verdict.warn .big {{ color:var(--warn) }}
.verdict .naive {{ color:var(--dim); font-size:13px; margin:10px 0 0 }}
table {{ width:100%; border-collapse:collapse; font-size:13px; margin-top:10px }}
th,td {{ text-align:left; padding:6px 8px; border-bottom:1px solid var(--line); vertical-align:top }}
th {{ color:var(--dim); font-weight:600 }}
tr.bad td:nth-child(3) {{ color:var(--bad) }}
tr.good td:nth-child(3) {{ color:var(--good) }}
details summary {{ cursor:pointer; color:var(--dim); font-size:13px; margin-top:10px }}
.kv {{ display:grid; grid-template-columns:130px 1fr; gap:6px 14px; font-size:14px }}
.kv div:nth-child(odd) {{ color:var(--dim) }}
.calc {{ border:1px solid var(--line); border-radius:6px; padding:16px 18px; background:#141821 }}
.calc label {{ display:block; margin:12px 0 4px; color:var(--dim); font-size:13px }}
.calc input {{ width:130px; background:#0b0d11; color:var(--fg); border:1px solid var(--line);
              border-radius:4px; padding:5px 7px; font:inherit }}
.calc .out {{ margin-top:16px; font-size:14px; line-height:1.9 }}
.calc .out b {{ color:var(--acc) }}
footer {{ margin-top:48px; color:var(--dim); font-size:12px; border-top:1px solid var(--line);
         padding-top:16px; line-height:1.7 }}
a {{ color:var(--acc) }}
</style></head><body><main>
<h1>noisegate</h1>
{intro_html}
{''.join(sections)}
<h2>Is your own suite big enough?</h2>
<div class="calc">
  <p class="dim">Same arithmetic the gate uses. Outcomes are pass or fail, so the
  per-case difference has a standard deviation of at most 0.5.</p>
  <label>cases in your suite</label>
  <input id="n" type="number" value="48" min="2" max="100000">
  <label>per-case difference sd (0.5 is the worst case)</label>
  <input id="sd" type="number" value="0.5" min="0.01" max="1" step="0.01">
  <div class="out" id="out"></div>
</div>
<footer>
Generated by noisegate {VERSION} from committed run files, with no model and no network.
A pass means the case's own check passed; this tool does not judge anything your cases do
not ask for. The p-value is a paired test on the same cases, never two independent
proportions, because paired comparisons are far more sensitive at small n.
</footer>
</main>
<script>
const DATA = {payload};
function calc() {{
  const n = Math.max(2, +document.getElementById('n').value || 2);
  const sd = Math.max(0.01, +document.getElementById('sd').value || 0.5);
  const z = 1.959963985 + 0.8416212336;
  const mde = z * sd / Math.sqrt(n);
  const need5 = Math.ceil(Math.pow(z * sd / 0.05, 2));
  const need10 = Math.ceil(Math.pow(z * sd / 0.10, 2));
  document.getElementById('out').innerHTML =
    'smallest detectable drop: <b>' + (mde*100).toFixed(1) + ' points</b> at 80% power<br>' +
    'cases needed to detect a 10 point drop: <b>' + need10 + '</b><br>' +
    'cases needed to detect a 5 point drop: <b>' + need5 + '</b>';
}}
document.getElementById('n').addEventListener('input', calc);
document.getElementById('sd').addEventListener('input', calc);
calc();
</script>
</body></html>
"""
