# Keep the current Nano ordering default

Selective abstention saved 0.141 capped attempts against seeded uniform ordering. The upper 95% bound was 0.211, below the practical target of 0.50. Against existing adaptive feedback it cost 0.219 attempts per pair.

| Arm | Trial 1 | Trial 2 | Trial 3 | Trial 4 | Mean capped attempts |
|---|---:|---:|---:|---:|---:|
| R0 seeded uniform | 8 | 16 | 20 | 24 | 4.469 |
| R1 existing adaptive | 8 | 18 | 31 | 57 | 4.109 |
| N exploration-matched neutral | 8 | 16 | 20 | 40 | 4.344 |
| A selective abstention | 8 | 16 | 20 | 42 | 4.328 |

All 128 pairs shared the same first choice across arms. All arms had zero timeouts. At trial two A tied R0 and N, two solves behind R1. At trial four A led R0 by 18 solves and N by two, and trailed R1 by 15.

| Comparator | Attempts saved by A (95% interval) | Trial-four solve change, percentage points (95% interval) |
|---|---:|---:|
| R0 | +0.141 (+0.078 to +0.211) | +14.06 (+7.81 to +21.09) |
| R1 | −0.219 (−0.461 to −0.063) | −11.72 (−27.34 to −1.56) |
| N | +0.016 (0.000 to +0.039) | +1.56 (0.00 to +3.91) |

**Improves R1 — no.** Existing adaptive ordering performed better on these families. **Earns adoption over R0 — no.** A cleared the solve-rate guardrail. It missed the attempts target, and the interval for retained updates versus N included zero. **Model consumer — unevaluated.** No inference ran.

A abstained on 206 of 340 eligible decisions (60.6%). On arrival-tie-precedence/2, seed 1013, A first diverged from R1 on trial three after a weak match. A solved on trial four and R1 missed, saving one capped attempt. On the same sibling with seed 1033, R1 solved on trial two at first divergence. A took until trial three.

The bootstrap resampled eight whole lineages 20,000 times, keeping siblings and seeds together. The same author wrote the fixtures and implementation. Answers stayed in evaluator code. These synthetic interactions share the existing ten-candidate catalog and projection.

## Development audit

All 4,608 prior slates replayed, including 4,187 scored trials and 421 post-solve references. The audit isolated the latest R1 update on identical history, remaining IDs and exploration. Of 317 eligible weak matches, 135 changed the next choice. Immediate verification improved 18 times, worsened 18 times and tied 99 times. Among 142 mismatches, 51 changed the choice, with 7 helpful, 6 harmful, 35 tied and 3 unknown. Only scored executions in the same case and seed supplied outcomes. Subsequent multistep counterfactuals remain unknown.

## Replay and review

Use CPython 3.13.5 and an exact-byte checkout with Git autocrlf disabled. The pre-score commit is b613d55054d50114e27d9c82658f422bf5ec8924. The scored manifest in results/preregistration.json records that commit. The raw trace has 1,859 scored rows with SHA-256 2587274cfb415011fe34052d039d452bcea25e614ca1c795a11db3553810a6c9.

    python -m benchmarks.engine1.abstention_audit old-cohort-audit
    python -m benchmarks.engine1.abstention_verify benchmarks/engine1/abstention/results
    python -m benchmarks.engine1.abstention_replay score fresh-replay --pre-score-commit b613d55054d50114e27d9c82658f422bf5ec8924
    python -m pytest -q tests/test_engine1_abstention.py tests/test_engine1_matched.py tests/test_engine1_ordering.py tests/test_watchdog.py

105 scoped tests passed. Offline replay checked ordered IDs, receipts referencing prior public feedback, matched first choices, neutral exploration, pair outcomes and timeout accounting. Timing varies by host.

At evidence publication #119 was open with queued CI. The challenger targets its branch. Landing on main requires the dependency and normal review. [Dependency #119](https://github.com/AetherAi4/Nano/pull/119) · [Challenger #120](https://github.com/AetherAi4/Nano/pull/120) · [Checks](https://github.com/AetherAi4/Nano/pull/120/checks)
The retained JSONL is gzip-compressed in Git. Decompress results/trial-trace.jsonl.gz to recover the exact named receipt. The verifier reads either representation.
