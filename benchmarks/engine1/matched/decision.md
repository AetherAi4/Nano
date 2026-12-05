# Nano Engine 1 matched feedback

**Verdict — keep opt-in.**

R1 used **0.104 more capped attempts** per pair than R0. The 95% lineage-cluster interval for attempts saved was −0.264 to +0.119, below the +0.50 target. R1 solved 79 pairs by trial four, compared with 96 for R0 and 90 for the exploration-matched neutral control. The feedback-only gain was −0.073 attempts with a 95% interval of −0.301 to +0.181. Engine 1 stays opt-in for the tested deterministic consumer.

| Arm | Solves at 1 / 2 / 3 / 4 | Misses | CPU timeouts | Mean capped attempts | CPU s | Wall s |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| R0 | 18 / 36 / 66 / 96 | 96 | 0 | 3.875 | 16.547 | 16.561 |
| R1 | 18 / 40 / 59 / 79 | 113 | 0 | 3.979 | 15.578 | 15.532 |
| H0 | 0 / 0 / 0 / 48 | 144 | 0 | 4.750 | 12.750 | 12.742 |
| H1 | 0 / 24 / 40 / 56 | 136 | 0 | 4.375 | 13.438 | 13.431 |
| R1_NEUTRAL | 18 / 36 / 66 / 90 | 102 | 0 | 3.906 | 15.672 | 15.638 |
| H1_NEUTRAL | 0 / 0 / 0 / 48 | 144 | 0 | 4.750 | 13.562 | 13.826 |

| Paired contrast | Attempts saved | 95% interval | 4-trial solve change (pp) | 95% interval (pp) |
| --- | ---: | ---: | ---: | ---: |
| R1/R0 | -0.104 | -0.264 to +0.119 | -8.9 | -16.5 to +5.0 |
| R1/H0 | +0.771 | +0.406 to +1.062 | +16.1 | -17.9 to +42.7 |
| R1/H1 | +0.396 | -0.044 to +0.794 | +12.0 | -3.8 to +26.9 |
| R1/R1_NEUTRAL | -0.073 | -0.301 to +0.181 | -5.7 | -18.3 to +9.7 |
| R1_NEUTRAL/R0 | -0.031 | -0.103 to +0.083 | -3.1 | -10.3 to +8.3 |
| H1/H1_NEUTRAL | +0.375 | -0.125 to +0.923 | +4.2 | -25.0 to +30.8 |

Intervals resample all siblings and seeds within each of eight lineages together. Fixture author and evaluator were the same, and all timelines are synthetic. Both initializer pairs matched on all 192 first slates and choices. Neutral feedback reproduced the static slate for every trial through trial three. On trial four, exploration changed the selected ID in all 192 full reference slates per initializer.

- **Helpful pair.** `aggregate-supersession/1`, seed 523. The first candidate matched the public decision and failed full verification. Its core family gained 3 energy units in priority, moving `sha256:bfac65b6f2d5b36c7e83c8a963285c7c35c6c1b2bf755a8dd11644a4528b2708` to the front for R1 on trial two. That candidate verified. R0 and neutral R1 instead picked `sha256:2f09d62fd64eb24fe93b3f77912995341cc2d44e4ce233334001eaab7ef07776` and missed by trial four. R1 saved 3 capped attempts.
- **Harmful pair.** `aggregate-supersession/1`, seed 631. The first candidate matched the public decision and failed full verification. Its identity family gained 3 energy units in priority, moving `sha256:2f09d62fd64eb24fe93b3f77912995341cc2d44e4ce233334001eaab7ef07776` to the front for R1 on trial two. R1 missed by trial four. R0 and neutral R1 chose `sha256:bfac65b6f2d5b36c7e83c8a963285c7c35c6c1b2bf755a8dd11644a4528b2708` and both verified on trial two. R1 cost 3 capped attempts.

**Model.** Replay required an approved, pinned Model 1 allocation. None was available for this run. Calls, input tokens, and output tokens were all zero.

**Pre-score commit.** `e6c1226f3f4e3eae0983ad8e0930ebd307119bd3`.

**Tests**

```sh
python -m pytest -q tests/test_engine1_matched.py tests/test_engine1_ordering.py tests/test_watchdog.py
```

## Replay and review

The full JSONL trace is committed as `trial-trace.jsonl.gz`. The SHA-256 of the raw trace is `09b5d09ea11c414e6449f30e32621c85958bb77e18e5244d93827011c60c17a9`.
The first occurrence of a verifier receipt contains its canonical body. Later trials reference its digest.
Reference slates after first verification are marked outside the scored window.

Extract the recorded trace with `python -m gzip -d benchmarks/engine1/matched/trial-trace.jsonl.gz`.
To rerun the experiment, use a checkout that preserves the source line endings and CPython 3.13.5.

```sh
git -c core.autocrlf=false worktree add --detach ../nano-118 9e7101d1473e57f45cf2110965cbb82d1c78ceb8
(cd ../nano-118 && python -m benchmarks.engine1.replay --split heldout --output engine1-trace.json)
python -m benchmarks.engine1.replay --split heldout --output engine1-trace.json
python -m benchmarks.engine1.matched_replay score \
  --manifest benchmarks/engine1/matched/preregistration.json \
  --pre-score-commit e6c1226f3f4e3eae0983ad8e0930ebd307119bd3 \
  --original-trace ../nano-118/engine1-trace.json \
  --refactored-trace engine1-trace.json --output engine1-matched-replay
```

The scoped test command passed all 100 tests on CPython 3.13.5. The raw trace was replayed from recorded
feedback, and the paired summary and intervals were recomputed from the CSV.
[Review and merge record](https://github.com/AetherAi4/Nano/pull/119) · [CI checks](https://github.com/AetherAi4/Nano/pull/119/checks)

