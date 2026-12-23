"""Model providers.

Four of them, and none of them needs an API key:

  replay   serves recorded outputs. Deterministic, instant, free. This is what
           CI and the demo page use.
  openai   any server that speaks the OpenAI chat-completions shape: llama.cpp
           server, vLLM, LM Studio, Ollama's /v1 endpoint. Local by default.
  ollama   Ollama's native /api/chat.
  command  any program: {prompt} is substituted into argv and stdout is the
           answer. This is the escape hatch that keeps the tool vendor-neutral.

A provider raises ProviderError with a human sentence when it cannot answer,
and the runner records that as an error rather than a failed check, because a
server that is down is not a model that got worse.
"""
from __future__ import annotations

import json
import shlex
import subprocess
import time
import urllib.error
import urllib.request
from typing import Any


class ProviderError(Exception):
    pass


class Provider:
    kind = "base"

    def __init__(self, cfg: dict, suite_defaults: dict | None = None):
        self.cfg = cfg
        self.defaults = suite_defaults or {}

    def describe(self) -> dict:
        return {"provider": self.kind}

    def generate(self, prompt: str, run_index: int) -> str:  # pragma: no cover - interface
        raise NotImplementedError


class ReplayProvider(Provider):
    """Serves recorded outputs so a gate can run with no model at all."""

    kind = "replay"

    def __init__(self, cfg: dict, suite_defaults: dict | None = None):
        super().__init__(cfg, suite_defaults)
        path = cfg["outputs"]
        with open(path, encoding="utf-8") as fh:
            raw = json.load(fh)
        if isinstance(raw, dict) and "outputs" in raw:
            raw = raw["outputs"]
        if not isinstance(raw, dict):
            raise ProviderError(f"{path}: expected an object of case id -> output")
        self.outputs = raw

    def describe(self) -> dict:
        return {"provider": "replay", "outputs": self.cfg["outputs"]}

    def generate(self, prompt: str, run_index: int) -> str:
        return ""  # replay is addressed by case id, see generate_for()

    def generate_for(self, case_id: str, run_index: int) -> str:
        if case_id not in self.outputs:
            raise ProviderError(f"no recorded output for case {case_id!r}")
        entry = self.outputs[case_id]
        if isinstance(entry, str):
            return entry
        if isinstance(entry, list):
            if not entry:
                raise ProviderError(f"empty recorded output list for case {case_id!r}")
            return entry[min(run_index, len(entry) - 1)]
        if isinstance(entry, dict) and "output" in entry:
            return entry["output"]
        raise ProviderError(f"case {case_id!r}: recorded output must be a string, list, or {{output}}")


class OpenAIProvider(Provider):
    kind = "openai"

    def describe(self) -> dict:
        return {"provider": "openai", "model": self.cfg.get("model"),
                "base_url": self.cfg.get("base_url", "http://127.0.0.1:8080")}

    def _messages(self, prompt: str) -> list[dict]:
        msgs = []
        system = self.cfg.get("system") or ""
        if system:
            msgs.append({"role": "system", "content": system})
        msgs.append({"role": "user", "content": prompt})
        return msgs

    def generate(self, prompt: str, run_index: int) -> str:
        base = (self.cfg.get("base_url") or "http://127.0.0.1:8080").rstrip("/")
        url = base + "/v1/chat/completions"
        body = {
            "model": self.cfg.get("model"),
            "messages": self._messages(prompt),
            "temperature": float(self.cfg.get("temperature", 0.0)),
            "max_tokens": int(self.cfg.get("max_tokens", 64)),
            "stream": False,
        }
        seed = self.cfg.get("seed")
        if seed is not None:
            body["seed"] = int(seed) + run_index if self.cfg.get("temperature", 0) > 0 else int(seed)
        data = json.dumps(body).encode("utf-8")
        req = urllib.request.Request(url, data=data, headers={
            "Content-Type": "application/json", "Authorization": "Bearer local"})
        try:
            with urllib.request.urlopen(req, timeout=float(self.cfg.get("timeout_s", 120))) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ProviderError(f"cannot reach {url}: {exc.reason}") from exc
        except json.JSONDecodeError as exc:
            raise ProviderError(f"{url} returned something that is not JSON") from exc
        try:
            return payload["choices"][0]["message"]["content"] or ""
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(f"{url} returned an unexpected shape: {str(payload)[:200]}") from exc


class OllamaProvider(Provider):
    kind = "ollama"

    def describe(self) -> dict:
        return {"provider": "ollama", "model": self.cfg.get("model"),
                "base_url": self.cfg.get("base_url", "http://127.0.0.1:11434")}

    def generate(self, prompt: str, run_index: int) -> str:
        base = (self.cfg.get("base_url") or "http://127.0.0.1:11434").rstrip("/")
        url = base + "/api/chat"
        msgs = []
        if self.cfg.get("system"):
            msgs.append({"role": "system", "content": self.cfg["system"]})
        msgs.append({"role": "user", "content": prompt})
        body = {
            "model": self.cfg.get("model"),
            "messages": msgs,
            "stream": False,
            "options": {"temperature": float(self.cfg.get("temperature", 0.0)),
                        "num_predict": int(self.cfg.get("max_tokens", 64))},
        }
        if self.cfg.get("seed") is not None:
            body["options"]["seed"] = int(self.cfg["seed"]) + (
                run_index if float(self.cfg.get("temperature", 0)) > 0 else 0)
        req = urllib.request.Request(url, data=json.dumps(body).encode("utf-8"),
                                     headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=float(self.cfg.get("timeout_s", 120))) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except urllib.error.URLError as exc:
            raise ProviderError(f"cannot reach {url}: {exc.reason}") from exc
        try:
            return payload["message"]["content"] or ""
        except (KeyError, TypeError) as exc:
            raise ProviderError(f"{url} returned an unexpected shape: {str(payload)[:200]}") from exc


class CommandProvider(Provider):
    """Runs any program. `{prompt}` and `{system}` in argv are substituted."""

    kind = "command"

    def describe(self) -> dict:
        return {"provider": "command", "argv": self.cfg.get("argv")}

    def generate(self, prompt: str, run_index: int) -> str:
        argv = [str(a).replace("{prompt}", prompt).replace("{system}", self.cfg.get("system", ""))
                for a in self.cfg["argv"]]
        started = time.perf_counter()
        try:
            proc = subprocess.run(argv, capture_output=True, text=True,
                                  timeout=float(self.cfg.get("timeout_s", 120)))
        except FileNotFoundError as exc:
            raise ProviderError(f"command not found: {argv[0]}") from exc
        except subprocess.TimeoutExpired as exc:
            raise ProviderError(f"command timed out after {self.cfg.get('timeout_s')}s") from exc
        if proc.returncode != 0:
            raise ProviderError(f"command exited {proc.returncode}: {proc.stderr.strip()[:200]}")
        self.last_elapsed_ms = (time.perf_counter() - started) * 1000
        return proc.stdout.strip()


def build(cfg: dict, suite_defaults: dict | None = None) -> Provider:
    kind = cfg.get("provider")
    if kind == "replay":
        return ReplayProvider(cfg, suite_defaults)
    if kind == "openai":
        return OpenAIProvider(cfg, suite_defaults)
    if kind == "ollama":
        return OllamaProvider(cfg, suite_defaults)
    if kind == "command":
        return CommandProvider(cfg, suite_defaults)
    raise ProviderError(f"unknown provider {kind!r}")
