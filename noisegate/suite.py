"""Loading and validating suites and run configurations.

Both files are JSON. That is deliberate: the tool has no dependencies, so it
cannot rely on PyYAML, and a suite that loads on any Python 3.9+ machine is
worth more than one with nicer syntax.

Validation reports every problem at once, each naming the case and the field
at fault, because a suite is usually written by hand and one error at a time
is a miserable way to find out.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

CHECK_TYPES = {"exact", "label", "json", "number", "regex", "rubric"}
PROVIDERS = {"replay", "openai", "ollama", "command"}


class SpecError(Exception):
    """A suite or config file is invalid. Carries every problem found."""

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("\n".join(problems))


@dataclass
class Case:
    id: str
    input: str
    check: dict
    tags: list[str] = field(default_factory=list)
    weight: float = 1.0

    def as_dict(self) -> dict:
        return {"id": self.id, "input": self.input, "check": self.check,
                "tags": self.tags, "weight": self.weight}


@dataclass
class Suite:
    name: str
    cases: list[Case]
    description: str = ""
    path: str = ""
    defaults: dict = field(default_factory=dict)

    @property
    def sha256(self) -> str:
        payload = json.dumps([c.as_dict() for c in self.cases], sort_keys=True,
                             ensure_ascii=False).encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def case(self, case_id: str) -> Case | None:
        for c in self.cases:
            if c.id == case_id:
                return c
        return None


def _read_json(path: str) -> Any:
    p = Path(path)
    if not p.exists():
        raise SpecError([f"{path}: file not found"])
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SpecError([f"{path}: not valid JSON: {exc}"]) from exc


def _validate_check(case_id: str, check: Any, problems: list[str]) -> None:
    where = f"case {case_id!r} field 'check'"
    if not isinstance(check, dict):
        problems.append(f"{where}: must be an object")
        return
    kind = check.get("type")
    if kind not in CHECK_TYPES:
        problems.append(f"{where}.type: {kind!r} is not one of {sorted(CHECK_TYPES)}")
        return
    if kind == "exact" and "expected" not in check:
        problems.append(f"{where}: 'exact' needs 'expected'")
    if kind == "label":
        if "expected" not in check:
            problems.append(f"{where}: 'label' needs 'expected'")
        if "labels" in check and not isinstance(check["labels"], list):
            problems.append(f"{where}.labels: must be a list")
    if kind == "json":
        if "required" not in check and "schema_keys" not in check:
            problems.append(f"{where}: 'json' needs 'required' (a map of dotted path -> expected value)")
        if "required" in check and not isinstance(check["required"], dict):
            problems.append(f"{where}.required: must be an object of dotted path -> expected value")
    if kind == "number":
        if "expected" not in check:
            problems.append(f"{where}: 'number' needs 'expected'")
        if "tolerance" in check and not isinstance(check["tolerance"], (int, float)):
            problems.append(f"{where}.tolerance: must be a number")
    if kind == "regex" and "pattern" not in check:
        problems.append(f"{where}: 'regex' needs 'pattern'")
    if kind == "rubric":
        items = check.get("items")
        if not isinstance(items, list) or not items:
            problems.append(f"{where}: 'rubric' needs a non-empty 'items' list")
        else:
            for i, item in enumerate(items):
                if not isinstance(item, dict) or "pattern" not in item:
                    problems.append(f"{where}.items[{i}]: needs a 'pattern'")


def load_suite(path: str) -> Suite:
    raw = _read_json(path)
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise SpecError([f"{path}: top level must be an object"])
    name = raw.get("suite")
    if not isinstance(name, str) or not name:
        problems.append("field 'suite': required, a non-empty string")
    cases_raw = raw.get("cases")
    if not isinstance(cases_raw, list) or not cases_raw:
        problems.append("field 'cases': required, a non-empty list")
        cases_raw = []

    cases: list[Case] = []
    seen: set[str] = set()
    for i, item in enumerate(cases_raw):
        if not isinstance(item, dict):
            problems.append(f"cases[{i}]: must be an object")
            continue
        cid = item.get("id")
        if not isinstance(cid, str) or not cid:
            problems.append(f"cases[{i}]: field 'id' is required and must be a string")
            continue
        if cid in seen:
            problems.append(f"cases[{i}]: duplicate id {cid!r}")
            continue
        seen.add(cid)
        if not isinstance(item.get("input"), str):
            problems.append(f"case {cid!r} field 'input': required, must be a string")
        _validate_check(cid, item.get("check"), problems)
        tags = item.get("tags", [])
        if not isinstance(tags, list):
            problems.append(f"case {cid!r} field 'tags': must be a list")
            tags = []
        weight = item.get("weight", 1.0)
        if not isinstance(weight, (int, float)):
            problems.append(f"case {cid!r} field 'weight': must be a number")
            weight = 1.0
        cases.append(Case(id=cid, input=item.get("input", ""), check=item.get("check", {}),
                          tags=tags, weight=float(weight)))

    if problems:
        raise SpecError(problems)
    return Suite(name=name, cases=cases, description=raw.get("description", ""),
                 path=str(path), defaults=raw.get("defaults", {}) or {})


def load_config(path: str) -> dict:
    raw = _read_json(path)
    problems: list[str] = []
    if not isinstance(raw, dict):
        raise SpecError([f"{path}: top level must be an object"])
    if not raw.get("id"):
        problems.append("field 'id': required, a short name for this configuration")
    provider = raw.get("provider")
    if provider not in PROVIDERS:
        problems.append(f"field 'provider': {provider!r} is not one of {sorted(PROVIDERS)}")
    if provider in {"openai", "ollama"} and not raw.get("model"):
        problems.append(f"field 'model': required for provider {provider!r}")
    if provider == "replay" and not raw.get("outputs"):
        problems.append("field 'outputs': required for provider 'replay' (path to recorded outputs)")
    if provider == "command" and not raw.get("argv"):
        problems.append("field 'argv': required for provider 'command' (a list, {prompt} is substituted)")
    if "repeats" in raw and (not isinstance(raw["repeats"], int) or raw["repeats"] < 1):
        problems.append("field 'repeats': must be an integer >= 1")
    if "temperature" in raw and not isinstance(raw["temperature"], (int, float)):
        problems.append("field 'temperature': must be a number")
    if problems:
        raise SpecError(problems)
    cfg = dict(raw)
    # paths in a config are relative to the config file, not to the shell
    base = Path(path).resolve().parent
    if cfg.get("provider") == "replay" and cfg.get("outputs"):
        out = Path(cfg["outputs"])
        cfg["outputs"] = str(out if out.is_absolute() else (base / out).resolve())
    cfg.setdefault("temperature", 0.0)
    cfg.setdefault("max_tokens", 64)
    cfg.setdefault("repeats", 1)
    cfg.setdefault("timeout_s", 120)
    cfg.setdefault("system", "")
    return cfg
