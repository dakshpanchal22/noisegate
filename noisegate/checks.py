"""Objective checks.

Every check answers one question: did this output satisfy the contract this
case declares? There is no model in here judging another model. A judge adds
its own variance, and the whole point of this tool is a verdict that can be
defended to someone who disagrees with you.

A check returns (passed, score, reason). `score` is 1.0 or 0.0 for the binary
checks and a fraction for `rubric`.
"""
from __future__ import annotations

import json
import re
from typing import Any

Result = tuple[bool, float, str]

_FENCE = re.compile(r"```(?:json|JSON)?\s*(.*?)```", re.S)
_NUMBER = re.compile(r"-?\d+(?:[.,]\d+)?")


def normalize(text: str, *, ignore_case: bool = True,
              collapse_whitespace: bool = True) -> str:
    out = text.strip()
    if collapse_whitespace:
        out = re.sub(r"\s+", " ", out)
    if ignore_case:
        out = out.lower()
    return out


def strip_punctuation(text: str) -> str:
    return text.strip().strip(".,;:!?\"'`*_ \t\n")


def extract_json(text: str) -> Any:
    """Parse the first JSON object in an output, tolerating a code fence.

    Small models wrap JSON in fences, prepend a sentence, or both. Treating
    that as a failed contract is correct for a strict gate, but a fence is a
    formatting habit rather than a wrong answer, so it is unwrapped here and
    the case's own check decides what matters.
    """
    text = text.strip()
    m = _FENCE.search(text)
    if m:
        text = m.group(1).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    start = min([i for i in (text.find("{"), text.find("[")) if i >= 0], default=-1)
    if start < 0:
        raise ValueError("no JSON object found in output")
    depth = 0
    for i in range(start, len(text)):
        ch = text[i]
        if ch in "{[":
            depth += 1
        elif ch in "}]":
            depth -= 1
            if depth == 0:
                return json.loads(text[start:i + 1])
    raise ValueError("unbalanced JSON in output")


def dotted_get(obj: Any, path: str) -> tuple[bool, Any]:
    cur = obj
    for part in path.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        elif isinstance(cur, list) and part.isdigit() and int(part) < len(cur):
            cur = cur[int(part)]
        else:
            return (False, None)
    return (True, cur)


def _values_equal(got: Any, want: Any) -> bool:
    if isinstance(want, bool) or isinstance(got, bool):
        return got is want
    if isinstance(want, (int, float)) and isinstance(got, (int, float)):
        return abs(float(got) - float(want)) < 1e-9
    return normalize(str(got)) == normalize(str(want))


def check(case_check: dict, output: str) -> Result:
    kind = case_check.get("type")
    fn = _CHECKS.get(kind)
    if fn is None:
        return (False, 0.0, f"unknown check type {kind!r}")
    try:
        return fn(case_check, output)
    except Exception as exc:  # a broken check must not kill a run
        return (False, 0.0, f"check raised {type(exc).__name__}: {exc}")


def _exact(spec: dict, output: str) -> Result:
    want = str(spec["expected"])
    got = normalize(output, ignore_case=spec.get("ignore_case", False),
                    collapse_whitespace=spec.get("normalize_whitespace", True))
    want_n = normalize(want, ignore_case=spec.get("ignore_case", False),
                       collapse_whitespace=spec.get("normalize_whitespace", True))
    if got == want_n:
        return (True, 1.0, "exact match")
    return (False, 0.0, f"expected {want_n!r}, got {got[:120]!r}")


def _label(spec: dict, output: str) -> Result:
    want = str(spec["expected"])
    labels = [str(x) for x in spec.get("labels", [])] or None
    got = strip_punctuation(normalize(output)).lower()
    want_n = strip_punctuation(normalize(want)).lower()
    if spec.get("contains"):
        if want_n in got:
            return (True, 1.0, f"contains {want!r}")
        return (False, 0.0, f"expected label {want!r}, got {got[:120]!r}")
    if got == want_n:
        return (True, 1.0, "label match")
    extra = ""
    if labels and got not in [strip_punctuation(normalize(x)).lower() for x in labels]:
        extra = f" (not one of the allowed labels {labels})"
    return (False, 0.0, f"expected label {want!r}, got {got[:120]!r}{extra}")


def _json(spec: dict, output: str) -> Result:
    try:
        obj = extract_json(output)
    except ValueError as exc:
        return (False, 0.0, f"output is not JSON: {exc}")
    required = spec.get("required", {})
    missing, wrong = [], []
    for path, want in required.items():
        present, got = dotted_get(obj, path)
        if not present:
            missing.append(path)
        elif not _values_equal(got, want):
            wrong.append(f"{path}={got!r} (expected {want!r})")
    if missing or wrong:
        bits = []
        if missing:
            bits.append("missing " + ", ".join(missing))
        if wrong:
            bits.append("wrong " + ", ".join(wrong))
        return (False, 0.0, "; ".join(bits))
    for path in spec.get("present", []):
        present, _ = dotted_get(obj, path)
        if not present:
            return (False, 0.0, f"missing {path}")
    return (True, 1.0, "json fields match")


def _number(spec: dict, output: str) -> Result:
    want = float(spec["expected"])
    tol = float(spec.get("tolerance", 0.0))
    m = _NUMBER.search(output.replace(",", ""))
    if not m:
        return (False, 0.0, f"no number in output: {output[:120]!r}")
    try:
        got = float(m.group(0))
    except ValueError:
        return (False, 0.0, f"unparseable number {m.group(0)!r}")
    if abs(got - want) <= tol + 1e-12:
        return (True, 1.0, f"number {got} within {tol} of {want}")
    return (False, 0.0, f"got {got}, expected {want} +/- {tol}")


def _regex(spec: dict, output: str) -> Result:
    flags = re.I if spec.get("ignore_case", True) else 0
    if re.search(spec["pattern"], output, flags) is None:
        return (False, 0.0, f"output does not match /{spec['pattern']}/")
    forbid = spec.get("must_not")
    if forbid and re.search(forbid, output, flags):
        return (False, 0.0, f"output matches forbidden /{forbid}/")
    return (True, 1.0, "pattern matched")


def _rubric(spec: dict, output: str) -> Result:
    flags = re.I if spec.get("ignore_case", True) else 0
    items = spec["items"]
    total = sum(float(i.get("weight", 1.0)) for i in items) or 1.0
    earned = 0.0
    failed = []
    for item in items:
        hit = re.search(item["pattern"], output, flags) is not None
        want = bool(item.get("must", True))
        ok = hit if want else not hit
        if ok:
            earned += float(item.get("weight", 1.0))
        else:
            failed.append(("missing " if want else "forbidden present: ") + item["pattern"])
    score = earned / total
    threshold = float(spec.get("threshold", 1.0))
    passed = score >= threshold - 1e-12
    reason = f"rubric {score:.2f} (threshold {threshold})"
    if failed:
        reason += "; " + "; ".join(failed[:3])
    return (passed, score, reason)


_CHECKS = {"exact": _exact, "label": _label, "json": _json,
           "number": _number, "regex": _regex, "rubric": _rubric}
