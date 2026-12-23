---
title: "A regression gate that knows what it cannot see"
subtitle: "Measuring the false-alarm rate of pass-count evaluation gates as a function of suite size"
author: "Daksh Panchal"
date: "23 December 2026"
---

## Abstract

Teams that ship LLM features test them with a suite of cases, compare the pass
count before and after a change, and treat any decrease as a regression. On a
suite of forty cases that procedure is not a test. We measure how often it is
wrong. Holding the prompt, the model and the machine fixed and varying only the
sampling seed, we find that a pass-count gate reports a regression in 40 to 47
percent of comparisons where nothing changed, and that the rate does not fall as
the suite grows: it stays near one half. A paired exact test on the same data
stays at or below its nominal 5 percent. We describe a gate that reports three
states instead of two, including "inconclusive, because this suite cannot resolve
a drop this small", and we report the minimum detectable effect of the suite
alongside every verdict. The contribution is the measurement and the working
tool, not the statistics, which are old.

## 1. The claim

A drop in an evaluation score is evidence of a regression only if the suite could
have detected a drop of that size. Most evaluation tooling does not ask the
question, and most reported differences are smaller than the effect the suite
could resolve [3]. We make this concrete by measuring it.

Three claims, each falsifiable:

1. A pass-count gate, which fails a build on any decrease in the number of
   passing cases, reports a regression at a rate near 50 percent when nothing has
   changed.
2. That rate does not improve with suite size, because a larger suite makes each
   difference smaller without turning the comparison into a test.
3. A paired exact test on the same runs holds its nominal false-positive rate,
   and reporting the suite's minimum detectable effect makes the remaining
   uncertainty visible instead of hiding it behind a pass.

## 2. Background

McNemar's test for paired binary outcomes dates from 1947 and needs no
introduction. The application to language-model evaluation is newer. Miller
gives a practical account of error bars for eval scores and a power analysis for
comparing two models [1]. Bowyer and colleagues argue that the central limit
theorem should not be used for evals with fewer than a few hundred datapoints,
and recommend exact or resampling methods instead [2]. Card and colleagues showed
that across NLP papers the mean reported improvement was often smaller than the
effect the test set could have detected [3].

Tooling has not caught up. promptfoo, DeepEval, the EleutherAI evaluation harness
and OpenWave's modeldiff all run cases and report aggregate scores or pass-to-fail
diffs. modeldiff, the closest in spirit to what we build, states in its own
limitations section that cases run sequentially with "no repeated sampling to
estimate variance", and lists repeated runs with variance reporting as future
work [4]. None of them reports whether an observed difference is larger than the
noise, and none reports the smallest effect the suite could detect.

## 3. Method

**Data.** Two suites over the same task: a support-triage assistant must return
one JSON object with a routing intent (`billing`, `technical`, `account`,
`shipping`) and the order id, or `"none"`. The 48-case suite is hand-written. The
500-case suite is generated from phrasings per intent; its accuracy is not
comparable with the hand-written suite and is not reported here. Only the noise
properties matter for this experiment.

**Model.** Qwen2.5-0.5B-Instruct, 4-bit quantised, running under llama.cpp on a
single CPU core. Temperature 0.7, so that repeated runs genuinely differ. No
network, no API key, no account.

**Runs.** Each case is run k times with different seeds: k = 5 for the 48-case
suite (240 generations) and k = 3 for the 500-case suite (1,500 generations).

**Design.** Nothing changes between any two runs in this experiment. For a given
suite size n we sample n cases, draw two disjoint runs per case, and ask two gates
the same question: did quality get worse?

* *Pass-count gate*: a regression if the candidate's score is lower.
* *Paired gate*: exact McNemar on the discordant pairs, two-sided, alpha 0.05.

We repeat this 400 times per size and report the fraction of trials in which each
gate reports a regression. Every such report is a false alarm by construction.

**Minimum detectable effect.** For a paired design,
`MDE = (z(1-alpha/2) + z(power)) * sd / sqrt(n)`, with `sd` the standard deviation
of the per-case difference and power 0.8. The gate uses it only to decide whether
a drop is inside the suite's blind spot; the reported p-value is always the exact
or permutation test.

## 4. Results

Table 1. False-alarm rate when nothing changed. 500-case suite, 5 runs per case
(2,500 generations), 400 resamples per size.

| cases n | mean \|delta\| | pass-count gate | paired gate | MDE |
| --- | --- | --- | --- | --- |
| 20 | 9.8% | 40.2% | 1.8% | 31.3% |
| 50 | 6.4% | 47.2% | 2.2% | 19.8% |
| 100 | 4.5% | 45.0% | 3.0% | 14.0% |
| 200 | 3.2% | 46.2% | 3.2% | 9.9% |
| 500 | 2.0% | 44.5% | 4.0% | 6.3% |

Table 2. Same design on the hand-written 48-case suite, 5 runs per case.

| cases n | mean \|delta\| | pass-count gate | paired gate | MDE |
| --- | --- | --- | --- | --- |
| 8 | 14.9% | 39.5% | 0.0% | 49.5% |
| 12 | 14.0% | 41.5% | 0.8% | 40.4% |
| 20 | 10.1% | 38.8% | 1.5% | 31.3% |
| 32 | 8.2% | 42.2% | 2.8% | 24.8% |
| 48 | 6.4% | 44.5% | 3.0% | 20.2% |

![Figure 1. False-alarm rate against suite size when nothing changed. The pass-count gate does not improve with more cases; it approaches 50 percent, because with an unchanged configuration the probability that the score falls is one half.](figure1.png)

Three observations.

First, the pass-count gate is wrong about half the time. At n = 500 it fired in
44.5 percent of trials, and the whole range 40.2 to 47.2 percent is consistent
with one half within sampling error: for an unchanged configuration the candidate
score is as likely to land above the baseline as below, so "any decrease" fires
with probability one half.

Second, more cases do not help. The mean absolute difference shrinks with n
(14.9 percent at n = 8, 2.0 percent at n = 500), which is why the gate feels
better calibrated on a large suite, but the probability of *any* negative
difference does not shrink. A bigger suite buys a smaller effect, not a decision.

Third, the paired gate tracks its nominal rate. Across ten measurements in two
suites it sits between 0.0 and 4.0 percent, all at or below alpha.

**A number we had to correct.** An earlier version of this experiment used three
runs per case, and at n = 500 the paired gate came out at 6.5 percent, above its
nominal 5. With only three runs there are six disjoint run pairs per case, and at
n = 500 the resampling trials share cases heavily, so the estimate was noisy. We
re-ran the whole 500-case suite with five runs per case (2,500 generations). The
rate fell to 4.0 percent, at or below alpha. The 6.5 percent was an artefact of
too few runs per case, not a property of the test, and we report both numbers
because the first one is the reason we ran the second experiment.

## 5. Limits

The suites are small and the task is one narrow classification-with-extraction
problem. Accuracy is not the subject; the noise properties are, and those depend
on the model and the temperature, not on the task. A model with lower per-case
variance would produce a lower false-alarm rate for the pass-count gate at small
n, though the asymptotic argument for 50 percent holds regardless.

The 500-case suite is generated, not hand-written. The resampling estimate at
n = 500 uses five runs per case, giving twenty disjoint run pairs per case.

We measure binary pass/fail only. Continuous scores, and judged scores from a
second model, have their own noise structure that this experiment does not
characterise.

## 6. What this implies

If a team's gate is "the score went down, block the merge", they are blocking on
a coin flip about half the time. Two changes follow, and both are cheap.

Report the minimum detectable effect next to every result. At n = 48 the suite in
this paper can resolve a 20 point drop at 80 percent power; a 5 point drop is
invisible. Stating that turns "we improved by 4 points" from a claim into an
admission.

Allow a third outcome. A gate that can only say pass or fail will always say one
of them, and on a small suite it will be wrong often enough that people learn to
ignore it. "Inconclusive, and here is how many cases you would need" is the
honest answer and it is actionable.

## 7. Artifact

`noisegate` implements the gate: exact McNemar for single runs, a paired
permutation test and bootstrap interval for repeated runs, the minimum detectable
effect, a flakiness ledger, and a calibration command that runs one configuration
against itself to measure its own noise floor. Zero dependencies, Python 3.9+,
runs in CI with no model and no key.

Code, suites, run files and the script that regenerates every number in this
paper: https://github.com/dakshpanchal22/noisegate
Live demo: https://dakshpanchal22.github.io/noisegate/

## References

[1] E. Miller. Adding Error Bars to Evals: A Statistical Approach to Language
Model Evaluations. arXiv:2411.00640, 2024.

[2] S. Bowyer et al. Position: Don't Use the CLT in LLM Evals With Fewer Than a
Few Hundred Datapoints. ICML 2025, PMLR v267; arXiv:2503.01747.

[3] D. Card, P. Henderson, U. Khandelwal, R. Jia, K. Mahowald, D. Jurafsky. With
Little Power Comes Great Responsibility. EMNLP 2020.

[4] OpenWave India. modeldiff: regression testing for local AI. PyPI
`openwave-modeldiff` 0.2.0, 2026. Limitations section and roadmap.

[5] Q. McNemar. Note on the sampling error of the difference between correlated
proportions or percentages. Psychometrika, 1947.
