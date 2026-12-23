"""Running a suite against a configuration.

A run is written to disk as it happens, one JSON line per case per repeat, so
a long local-model run can be stopped and resumed without paying for the same
generation twice. On a CPU-only machine a 50-case suite against a small model
takes minutes, and losing that to a closed laptop is the kind of thing that
makes people stop using a tool.
"""
from __future__ import annotations

import datetime as _dt
import hashlib
import json
import time
from pathlib import Path

from . import checks, providers
from .suite import Suite

RUN_FORMAT = 1


def _now() -> str:
    return _dt.datetime.now(_dt.timezone.utc).isoformat(timespec="seconds")


def _jsonl_path(out_path: str) -> Path:
    p = Path(out_path)
    return p.with_suffix(".jsonl")


def _load_done(jsonl: Path) -> dict[tuple[str, int], dict]:
    done: dict[tuple[str, int], dict] = {}
    if not jsonl.exists():
        return done
    for line in jsonl.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            rec = json.loads(line)
        except json.JSONDecodeError:
            continue
        done[(rec.get("case_id"), int(rec.get("run", 0)))] = rec
    return done


def run_suite(suite: Suite, cfg: dict, out_path: str, *, resume: bool = True,
              max_seconds: float | None = None, tag: str | None = None,
              progress=None) -> dict:
    provider = providers.build(cfg, suite.defaults)
    repeats = int(cfg.get("repeats", 1))
    cases = [c for c in suite.cases if not tag or tag in c.tags]
    jsonl = _jsonl_path(out_path)
    done = _load_done(jsonl) if resume else {}
    if not resume and jsonl.exists():
        jsonl.unlink()

    started = time.time()
    stop_reason = "complete"
    new_records = 0
    for case in cases:
        for run_index in range(repeats):
            if (case.id, run_index) in done:
                continue
            if max_seconds is not None and (time.time() - started) > max_seconds:
                stop_reason = "time budget reached"
                break
            t0 = time.perf_counter()
            error = None
            output = ""
            try:
                if isinstance(provider, providers.ReplayProvider):
                    output = provider.generate_for(case.id, run_index)
                else:
                    output = provider.generate(case.input, run_index)
            except providers.ProviderError as exc:
                error = str(exc)
            elapsed = (time.perf_counter() - t0) * 1000.0
            if error:
                passed, score, reason = False, 0.0, error
            else:
                passed, score, reason = checks.check(case.check, output)
            rec = {
                "case_id": case.id,
                "run": run_index,
                "output": output,
                "output_sha256": hashlib.sha256(output.encode("utf-8")).hexdigest(),
                "passed": bool(passed),
                "score": round(float(score), 6),
                "reason": reason,
                "latency_ms": round(elapsed, 1),
                "error": error,
                "tags": case.tags,
            }
            with jsonl.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            done[(case.id, run_index)] = rec
            new_records += 1
            if progress:
                progress(case.id, run_index, repeats, rec)
        else:
            continue
        break

    records = [done[(c.id, r)] for c in cases for r in range(repeats) if (c.id, r) in done]
    result = {
        "noisegate_run": RUN_FORMAT,
        "suite": suite.name,
        "suite_sha256": suite.sha256,
        "config": {k: v for k, v in cfg.items() if k != "outputs"},
        "provider": provider.describe(),
        "created": _now(),
        "repeats": repeats,
        "complete": stop_reason == "complete",
        "stop_reason": stop_reason,
        "case_count": len(cases),
        "records": records,
    }
    Path(out_path).write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    result["_new_records"] = new_records
    return result


def load_run(path: str) -> dict:
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"{path}: no such run file")
    data = json.loads(p.read_text(encoding="utf-8"))
    if data.get("noisegate_run") != RUN_FORMAT:
        raise ValueError(f"{path}: not a noisegate run file (format {data.get('noisegate_run')})")
    return data
