# Nano Engine 1 held-out results

**Keep Engine 1 opt-in.** Adaptive ordering gained 0.58 capped attempts against the static heuristic and lost 0.22 against uniform random. It met the 0.50-attempt threshold against static only. The scored consumer was deterministic. The model arm was unavailable because no approved pinned allocation was attached. Model calls, tokens and inference wall time were zero.

The experiment used four trials and 250 ms process CPU per case-policy-seed. The paired denominator is 12 synthetic cases in six lineages across five seeds. A miss counts as five attempts. Deterministic arms repeat over the same seeds. Timings sum time to first solve or the budget limit. All arms recorded zero CPU timeouts.

| Policy | Solves by trial 1 / 2 / 3 / 4 | Misses | Mean capped attempts | Process CPU (s) | Wall (s) | Ordering wall (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Uniform random | 6 / 10 / 18 / 24 | 36 | 4.03 | 4.969 | 5.139 | 3.07 |
| Static heuristic | 0 / 0 / 0 / 10 | 50 | 4.83 | 4.109 | 4.190 | 7.35 |
| Adaptive | 0 / 5 / 15 / 25 | 35 | 4.25 | 4.609 | 4.696 | 7.34 |

Process timing uses CPython 3.13.5 on Windows. Aggregate measured ordering CPU was 15.625 ms for random and rounded to zero for static and adaptive. Order-time wall measurements retain the small reranking costs. Development solves at the same trial budget were 8/20 for random, 0/20 for static, and 10/20 for adaptive.

## Paired first solves

Entries follow seeds 17, 29, 43, 59 and 71 in that order.

| Case | Uniform random | Static heuristic | Adaptive |
| --- | --- | --- | --- |
| receiver-cutoff/1 | 1, miss, miss, miss, miss | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| receiver-cutoff/2 | 1, miss, miss, miss, miss | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| epoch-rollover/1 | miss, 3, miss, 3, 4 | miss, miss, miss, miss, miss | 3, 3, 3, 3, 3 |
| epoch-rollover/2 | miss, 3, miss, 3, 4 | miss, miss, miss, miss, miss | 3, 3, 3, 3, 3 |
| forwarded-evidence/1 | miss, 3, miss, 3, 4 | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| forwarded-evidence/2 | miss, 3, miss, 3, 4 | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| direct-publisher/1 | 2, miss, 4, 2, miss | 4, 4, 4, 4, 4 | 2, 2, 2, 2, 2 |
| direct-publisher/2 | 2, miss, 4, 2, miss | 4, 4, 4, 4, 4 | miss, miss, miss, miss, miss |
| missing-readout/1 | 1, miss, miss, miss, miss | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| missing-readout/2 | 1, miss, miss, miss, miss | miss, miss, miss, miss, miss | miss, miss, miss, miss, miss |
| bound-publisher/1 | miss, miss, 1, miss, miss | miss, miss, miss, miss, miss | 4, 4, 4, 4, 4 |
| bound-publisher/2 | miss, miss, 1, miss, miss | miss, miss, miss, miss, miss | 4, 4, 4, 4, 4 |

## What the updates changed

- **Beneficial update.** On `epoch-rollover/1`, seed 17, trial 2 matched the public check and gave the identity family a −3 energy offset. The eventual winner rose from rank 4 to 1 before exploration. It passed the independent watchdog checks on trial 3.
- **Harmful update.** On `receiver-cutoff/1`, seed 17, trial 2 matched the public check and gave the health family a −3 offset. A verifier-valid program fell from rank 3 to 4. The adaptive arm missed under the primary budget.
- A verified catalog candidate moved down after an update on `direct-publisher/2`, `forwarded-evidence/1`, `forwarded-evidence/2`, `missing-readout/1`, `missing-readout/2`, `receiver-cutoff/1`, `receiver-cutoff/2`. These comparisons undo just the latest update on the same remaining catalog before applying exploration.

For the complete tokenizer-to-verifier example, `epoch-rollover/1` contained a later healthy report for the older resource generation. On trial 3 the orderer placed `sha256:2f09d62fd64eb24fe93b3f77912995341cc2d44e4ce233334001eaab7ef07776` first and the deterministic consumer selected it. Nano lexed the program into 46 tokens, admitted checked IR `sha256:9e029206f38be4f18855ef2423ce62dbd53d2c22b39fe874658170406b55d034`, and proposed `PAUSE`. Receipt `sha256:c1ff68faf585836f8b2b220b4b18abc4a32f1fa069289ee2ac3bba04338282e0` replayed successfully. The focal result and the evaluator's counterexamples both passed.

## Reproduce

```sh
python -m benchmarks.engine1.replay --split heldout --output engine1-trace.json
```

- Preregistered commit `2a557fdc7d78171c0508412ec7e2d0ff25b871ca` on Nano base `a1884e4fbbcb5bf6f4345e5856d0ce1348d8764d`
- Catalog `sha256:2dc69c275adbbefc9bafd4f7ad6931d5df346c48beef3e00968abe7756559ce9`
- Development split `sha256:f0e41fd714063a109869a6467651223f3a2cfbc9cc1a610a30df434bb383a128`
- Held-out split `sha256:0aaea4d077d4fd580af47febb59e5f0fbb1855e77bcf7cfb0330d638508c00a2`
- [Recorded per-trial trace](heldout-trace.json.gz), gzip SHA-256 `216796c6df8d7fee2a72ab56ba94ecc4b155d5b69ba92ffd65d1d286d6b2d837` and JSON SHA-256 `cf81a258ad1f3651a5e089d208c2c875e4969eb05e988737a37c2b1921628696`
- Scoped qualification `python -m pytest -q tests/test_engine1_ordering.py tests/test_watchdog.py` passed 96 tests. It included a scripted check of the exact model slate handoff. The pinned Model 1 backend requires a qualified run under an existing allocation.

The split tests synthetic evidence lineages from one fixture author. The experiment isolates the evaluator's inputs at the policy interface. The results measure this consumer, catalog and budget.
