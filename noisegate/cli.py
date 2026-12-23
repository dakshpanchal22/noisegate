"""Command line interface.

Exit codes are the contract with CI:

  0  no regression (or the drop is below the threshold you set)
  1  regression
  3  inconclusive: the drop matters but the suite cannot resolve it
  2  bad input, unreachable model, or a broken suite file

3 is separate from 1 on purpose. A team that fails the build on "I cannot
tell" is making a different choice from one that fails only on a proven
regression, and the exit code lets them make it with --fail-on-inconclusive.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import gate as gate_mod
from . import report as report_mod
from . import runner
from . import stats
from .suite import SpecError, load_config, load_suite

EXIT_OK, EXIT_REGRESSION, EXIT_USAGE, EXIT_INCONCLUSIVE = 0, 1, 2, 3


def _die(msg: str, code: int = EXIT_USAGE) -> int:
    print(msg, file=sys.stderr)
    return code


def cmd_validate(args) -> int:
    ok = True
    for path in args.files:
        try:
            suite = load_suite(path)
            print(f"OK: {path} - {len(suite.cases)} cases, suite {suite.name!r}")
        except SpecError as exc:
            ok = False
            print(f"INVALID: {path}", file=sys.stderr)
            for problem in exc.problems:
                print(f"  {problem}", file=sys.stderr)
    return EXIT_OK if ok else EXIT_USAGE


def cmd_run(args) -> int:
    suite = load_suite(args.suite)
    cfg = load_config(args.config)
    if args.repeats:
        cfg["repeats"] = args.repeats
    started = time.time()
    last = [0.0]

    def progress(case_id, run_index, repeats, rec):
        now = time.time()
        if now - last[0] > 1.0 or rec.get("error"):
            last[0] = now
            mark = "PASS" if rec["passed"] else ("ERR " if rec.get("error") else "FAIL")
            print(f"  {case_id:<18} run {run_index + 1}/{repeats}  {mark}  "
                  f"{rec['latency_ms']:.0f} ms", file=sys.stderr)

    result = runner.run_suite(suite, cfg, args.out, resume=not args.no_resume,
                              max_seconds=args.max_seconds, tag=args.tag,
                              progress=progress)
    elapsed = time.time() - started
    done = len(result["records"])
    total = result["case_count"] * result["repeats"]
    print(f"\n{cfg.get('id')}: {done}/{total} records, {result['_new_records']} new, "
          f"{elapsed:.1f}s -> {args.out}")
    if not result["complete"]:
        print(f"stopped early ({result['stop_reason']}); run the same command again to resume")
        return EXIT_OK
    return EXIT_OK


def cmd_gate(args) -> int:
    baseline = runner.load_run(args.baseline)
    candidate = runner.load_run(args.candidate)
    if args.first:
        for run in (baseline, candidate):
            keep = {c["id"] for c in run.get("_suite_cases", [])[: args.first]}
            if keep:
                run["records"] = [r for r in run["records"] if r["case_id"] in keep]
            else:
                seen, keep2 = [], set()
                for r in run["records"]:
                    if r["case_id"] not in keep2 and len(keep2) < args.first:
                        keep2.add(r["case_id"])
                run["records"] = [r for r in run["records"] if r["case_id"] in keep2]
    result = gate_mod.compare(baseline, candidate, alpha=args.alpha, power=args.power,
                              min_effect_points=args.min_effect)
    if args.format == "json":
        text = report_mod.render_json(result)
    elif args.format == "markdown":
        text = report_mod.render_markdown(result)
    elif args.format == "html":
        text = report_mod.render_html_page([result], title=args.title or "noisegate")
    else:
        text = report_mod.render_text(result)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
        print(f"wrote {args.out}")
    else:
        print(text)

    if args.fail_on_inconclusive and result.verdict == "inconclusive":
        return EXIT_INCONCLUSIVE
    if result.verdict == "regression":
        return EXIT_REGRESSION
    if result.verdict == "inconclusive":
        return EXIT_INCONCLUSIVE
    return EXIT_OK


def cmd_calibrate(args) -> int:
    """Run the same configuration twice and gate it against itself.

    This is the check that makes the gate trustworthy: on a suite that has not
    changed, the tool must not report a regression. Whatever it does report is
    the noise floor of this model, this suite and this machine.
    """
    suite = load_suite(args.suite)
    cfg = load_config(args.config)
    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    a = str(out_dir / "calibration-a.json")
    b = str(out_dir / "calibration-b.json")
    print(f"calibrating {cfg.get('id')} on {suite.name}: two identical runs", file=sys.stderr)
    runner.run_suite(suite, cfg, a, resume=args.resume)
    runner.run_suite(suite, cfg, b, resume=args.resume)
    result = gate_mod.compare(runner.load_run(a), runner.load_run(b),
                              alpha=args.alpha, power=args.power,
                              min_effect_points=args.min_effect)
    print(report_mod.render_text(result))
    print("\n  A regression here would be a false alarm: nothing changed between the runs.")
    return EXIT_OK if result.verdict != "regression" else EXIT_REGRESSION


def cmd_plan(args) -> int:
    sd = args.sd
    if args.n:
        mde = stats.mde_paired(sd, args.n, alpha=args.alpha, power=args.power)
        print(f"With {args.n} cases and a per-case difference sd of {sd:.2f}, the smallest "
              f"drop this suite can detect at {int(args.power * 100)}% power is "
              f"{mde * 100:.1f} points.")
    if args.effect:
        n = stats.n_required(sd, args.effect / 100.0, alpha=args.alpha, power=args.power)
        print(f"To detect a {args.effect:.1f} point drop at {int(args.power * 100)}% power "
              f"you need {n} cases (sd {sd:.2f}, alpha {args.alpha}).")
    return EXIT_OK


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="noisegate",
        description="Regression gate for LLM apps: tells a real drop from noise, and tells "
                    "you when your suite is too small to know the difference.")
    p.add_argument("--version", action="version", version=f"noisegate {report_mod.VERSION}")
    sub = p.add_subparsers(dest="command", required=True)

    v = sub.add_parser("validate", help="check suite files")
    v.add_argument("files", nargs="+")
    v.set_defaults(func=cmd_validate)

    r = sub.add_parser("run", help="run a suite against one configuration")
    r.add_argument("suite")
    r.add_argument("--config", required=True)
    r.add_argument("--out", required=True)
    r.add_argument("--repeats", type=int, default=None,
                   help="override repeats from the config")
    r.add_argument("--tag", default=None, help="only cases carrying this tag")
    r.add_argument("--max-seconds", type=float, default=None,
                   help="stop cleanly after this long; re-run to resume")
    r.add_argument("--no-resume", action="store_true")
    r.set_defaults(func=cmd_run)

    g = sub.add_parser("gate", help="compare two runs and decide")
    g.add_argument("baseline")
    g.add_argument("candidate")
    g.add_argument("--alpha", type=float, default=gate_mod.ALPHA)
    g.add_argument("--power", type=float, default=gate_mod.POWER)
    g.add_argument("--min-effect", type=float, default=5.0,
                   help="smallest drop in points worth failing a build over (default 5)")
    g.add_argument("--first", type=int, default=None,
                   help="only the first N cases, to see what a smaller suite would conclude")
    g.add_argument("--format", choices=["text", "markdown", "json", "html"], default="text")
    g.add_argument("--out", default=None)
    g.add_argument("--title", default=None)
    g.add_argument("--fail-on-inconclusive", action="store_true")
    g.set_defaults(func=cmd_gate)

    c = sub.add_parser("calibrate", help="run one configuration twice and gate it against itself")
    c.add_argument("suite")
    c.add_argument("--config", required=True)
    c.add_argument("--out-dir", required=True)
    c.add_argument("--alpha", type=float, default=gate_mod.ALPHA)
    c.add_argument("--power", type=float, default=gate_mod.POWER)
    c.add_argument("--min-effect", type=float, default=5.0)
    c.add_argument("--resume", action="store_true")
    c.set_defaults(func=cmd_calibrate)

    pl = sub.add_parser("plan", help="how many cases do you need")
    pl.add_argument("--n", type=int, default=None)
    pl.add_argument("--sd", type=float, default=0.5)
    pl.add_argument("--effect", type=float, default=None, help="target drop in points")
    pl.add_argument("--alpha", type=float, default=gate_mod.ALPHA)
    pl.add_argument("--power", type=float, default=gate_mod.POWER)
    pl.set_defaults(func=cmd_plan)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return args.func(args)
    except SpecError as exc:
        print("invalid input:", file=sys.stderr)
        for problem in exc.problems:
            print(f"  {problem}", file=sys.stderr)
        return EXIT_USAGE
    except FileNotFoundError as exc:
        return _die(str(exc))
    except ValueError as exc:
        return _die(str(exc))
    except KeyboardInterrupt:
        return _die("interrupted", 130)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
