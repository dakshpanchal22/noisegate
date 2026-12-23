# noisegate

A regression gate for LLM apps that tells a real drop from noise, and tells you when
your test suite is too small to know the difference.

Free, local, no API key, no account, no dependencies. Python 3.9+.

```bash
python3 -m noisegate gate runs/baseline.json runs/candidate.json
```

```
  baseline   detailed-prompt        52.1%   95% CI 38.3%-65.5%   x1
  candidate  terse-prompt            0.0%   95% CI 0.0%-7.4%    x1

  delta      -52.1 points      bootstrap 95% CI -66.7 to -37.5
  test       McNemar exact        25 pass->fail, 0 fail->pass, 25 discordant of 48
  p          <0.0001   (alpha 0.05)
  power      this suite resolves drops of 20.4% or larger at 80% power

  VERDICT   REGRESSION
```

## The problem it exists for

Every eval tool compares pass counts and calls any decrease a regression. On a suite
of forty cases that is a coin flip with a green tick on it.

Measured on this repo's own demo, nothing changed at all:

```
same prompt, same model, same machine, same 48 cases, different sampling seed
run A 47.9%   run B 39.6%   delta -8.3 points   11 cases pass -> fail
```

An 8.3 point drop produced by nothing. A pass-count gate fails that build and sends
someone hunting a bug that does not exist. noisegate returns `INCONCLUSIVE`, because
at 48 cases it can only resolve drops of about 25 points, and it says so.

That is the whole tool: **a drop is only evidence if your suite could have seen it.**

## Three verdicts, not two

| verdict | meaning | exit code |
| --- | --- | --- |
| `REGRESSION` | the drop survives a paired test at your alpha | 1 |
| `NO REGRESSION` | no significant drop, or a drop below the size you said you care about | 0 |
| `INCONCLUSIVE` | the drop matters but this suite cannot resolve it | 3 |

A gate that can only say pass or fail will always say one of them. `3` is separate from
`1` so a team can choose whether "I cannot tell" breaks the build
(`--fail-on-inconclusive`).

## Quick start, no model needed

Recorded outputs are committed, so the whole thing runs offline in under a second:

```bash
git clone https://github.com/dakshpanchal22/noisegate
cd noisegate
python3 -m noisegate validate examples/support-triage/suite.json
python3 -m noisegate gate examples/support-triage/runs/baseline.json \
                         examples/support-triage/runs/candidate-terse.json
python3 tools/build_demo.py          # rebuilds the demo page from the run files
```

## Against a real model

Any of these, all free:

```json
{ "id": "local", "provider": "openai", "base_url": "http://127.0.0.1:8080",
  "model": "qwen2.5-0.5b-instruct", "system": "You route support tickets...",
  "temperature": 0, "max_tokens": 48, "repeats": 1, "seed": 42 }
```

* `openai` - any server speaking chat-completions: llama.cpp, vLLM, LM Studio, Ollama's `/v1`.
* `ollama` - Ollama's native API.
* `command` - any program; `{prompt}` is substituted into argv, stdout is the answer.
* `replay` - recorded outputs. This is what CI and the demo use.

```bash
# llama.cpp, one CPU core, no key
llama-server -m qwen2.5-0.5b-instruct-q4_k_m.gguf -c 2048 -t 4 --port 8080
python3 -m noisegate run examples/support-triage/suite.json \
  --config examples/support-triage/configs/baseline.json --out /tmp/base.json
python3 -m noisegate run examples/support-triage/suite.json \
  --config examples/support-triage/configs/candidate-terse.json --out /tmp/cand.json
python3 -m noisegate gate /tmp/base.json /tmp/cand.json
```

Long runs resume: each case is written to disk as it finishes, so `--max-seconds 60`
plus a re-run costs nothing twice.

## What the numbers are

48 hand-written support-triage cases. The model must return one JSON object with the
routing intent and the order id, or `"none"`. Objective check, no judge model.

`Qwen2.5-0.5B-Instruct` Q4 under llama.cpp, one CPU core, 0.55 s per case.

| prompt edit | score | delta | p | verdict |
| --- | --- | --- | --- | --- |
| terse rewrite, drops the JSON contract | 0.0% | -52.1 | <0.0001 | **REGRESSION** |
| drop the four label definitions | 64.6% | +12.5 | 0.21 | NO REGRESSION |
| add "Keep the answer short." | 62.5% | +10.4 | 0.0625 | NO REGRESSION |
| one example instead of four | 56.2% | +4.2 | 0.75 | NO REGRESSION |
| examples before rules, same content | 47.9% | -4.2 | 0.81 | NO REGRESSION |

Baseline 52.1%. The two "improvements" at the top are not significant. A team that
shipped the no-definitions prompt believing it had won 12 points would be shipping on
noise.

## The experiment: how often is a pass-count gate wrong?

Holding the prompt, the model and the machine fixed and varying only the sampling
seed, nothing changed between any two runs. Any regression reported is a false
alarm by construction. 500-case suite, 5 runs per case (2,500 generations), 400 resamples per size:

| cases n | mean \|delta\| | pass-count gate | noisegate | smallest drop it can resolve |
| --- | --- | --- | --- | --- |
| 20 | 9.8% | 40.2% | 1.8% | 31.3% |
| 50 | 6.4% | 47.2% | 2.2% | 19.8% |
| 100 | 4.5% | 45.0% | 3.0% | 14.0% |
| 200 | 3.2% | 46.2% | 3.2% | 9.9% |
| 500 | 2.0% | 44.5% | 4.0% | 6.3% |

The pass-count gate is wrong about half the time, and **more cases do not fix it**:
it stays in the 40 to 47 percent band at every size, consistent with one half,
because with an unchanged configuration the score is as likely to land above the
baseline as below. A bigger suite buys a smaller effect, not a decision.

The same design on the hand-written 48-case suite with 5 runs per case gives
39.5, 41.5, 38.8, 42.2 and 44.5 percent for the pass-count gate at n = 8, 12, 20,
32 and 48, against 0.0, 0.8, 1.5, 2.8 and 3.0 percent for the paired gate.

A number we had to correct: with three runs per case the paired gate came out at
6.5 percent at n = 500, above alpha. Re-running the whole suite with five runs per
case (2,500 generations) brought it to 4.0 percent. The first figure was an
artefact of too few runs, and both are reported in the paper.

Reproduce every number above with no model and no network:

```bash
python3 tools/noise_floor.py examples/support-triage-500/runs/noise-floor.json 20,50,100,200,500
python3 tools/noise_floor.py examples/support-triage/runs/noise-floor-k5.json 8,12,20,32,48
```

The paper is in `paper/`: `paper/paper.md`, and `paper/noisegate-paper.pdf`.

## How the verdict is reached

1. Each case is run against both configurations on the same inputs.
2. Per-case pass rates are compared, not two independent totals. A paired comparison
   throws away the difficulty of each case and keeps only what changed.
3. One run per configuration: **exact McNemar** on the discordant pairs. No normal
   approximation, valid at n=12.
4. More than one run: **paired permutation test** on the per-case differences, plus a
   percentile bootstrap confidence interval.
5. **Minimum detectable effect** from the observed per-case difference spread:
   `(z(1-a/2) + z(power)) * sd / sqrt(n)`. If the observed drop is smaller than that,
   the suite cannot see it and the verdict is `INCONCLUSIVE`.

`tests/test_stats.py` checks this empirically: simulated data with a true effect equal
to the computed MDE is detected about 80% of the time, and under the null the false
positive rate is about 5%.

## In CI

```yaml
- run: python3 -m noisegate run tests/llm/suite.json -c replay.json -o runs/cand.json
- run: python3 -m noisegate gate runs/baseline.json runs/cand.json --format markdown --out report.md
```

Exit codes: `0` ok, `1` regression, `3` inconclusive, `2` bad input. `--format` also
takes `json` and `html`.

Calibrate the gate on your own suite before you trust it:

```bash
python3 -m noisegate calibrate examples/support-triage/suite.json \
  --config examples/support-triage/configs/calibration-a.json --out-dir /tmp/cal
```

Two identical runs, gated against each other. Anything that reports there is your noise
floor, not a regression.

## What it does not do

* It does not judge free text. If your cases cannot be checked mechanically, this tool
  will not help you, and an LLM judge would add its own noise to the thing you are
  trying to measure.
* It does not measure anything your cases do not ask for. 48 cases about ticket routing
  say nothing about summarisation quality.
* It does not fix an underpowered suite. It tells you the suite is underpowered and how
  many cases you would need (`noisegate plan --effect 5 --sd 0.5`).
* Latency is reported, never gated on: CI runners are noisy.

## Why not just use promptfoo / DeepEval / modeldiff

Use them, they are good. They run cases and diff outputs, and modeldiff in particular
does the same replay-and-compare job well. What none of them do is decide whether the
difference is larger than the noise, or tell you the smallest effect your suite could
detect. modeldiff's own limitations section says it: no repeated sampling to estimate
variance, listed as future work.

This is that layer. It is not a replacement for a full eval framework.

MIT.
