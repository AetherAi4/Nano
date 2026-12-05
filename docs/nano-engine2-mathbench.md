# Nano Engine 2 CPU benchmark

The reference producer and independent checker use Python 3.10+ and the standard library. Run both from the repository root or after installing the package. They need only the public synthetic inputs in this directory's companion package.

```sh
python -m nano_mathbench.benchmark ./engine2-results
python -m nano_mathbench.checker ./engine2-results
```

The [reference receipt](nano-engine2-mathbench-receipt.json) records the CPython 3.13.5 Windows run. Local CPU and wall times vary between runs. The enumeration's memory measurement is the process's peak resident working set through the end of that stage, including interpreter and imports. Catalog construction, policy execution, trials to find a match, and trials to prove optimality have separate accounting.

## Which parameter grows in the quasi-polynomial result?

Anthropic's result concerns certain module-lattice problems over power-of-two cyclotomic rings. Denote ring degree by **n** and module rank by **k**. CIRG summarizes the running time as `n^(poly(k) log n)`, suppressing polynomial input-length factors, which is `n^O(log n)` at fixed rank. Sections 9.6 and 12.5 of the paper distinguish these growing-degree families and their hypotheses from the standardized parameter sets. [Paper and formalization](https://github.com/anthropics/formal-math/tree/main/lattices) · [CIRG assessment](https://cirg.org/statements/1/)

| Case | Ring degree n | Module dimension parameters |
| --- | ---: | --- |
| Growing-degree family in the paper | Increases through powers of two | Fixed or bounded as required by the theorem, with other hypotheses on the inputs |
| ML-KEM-512 / 768 / 1024 | 256 | k = 2 / 3 / 4 |
| ML-DSA-44 / 65 / 87 | 256 | (k, ℓ) = (4,4) / (6,5) / (8,7) |

ML-KEM and ML-DSA also vary other parameters between sets. The fixed-degree row is outside the direction of growth that gives the stated speedup. CIRG uses **2^1000 quantum operations** as a scale comparison for this specific approach on ML-KEM-512 and ML-DSA-44. It is an assessment of the approach's impracticality under favorable assumptions. The paper separately describes why its practical parameter calculations fail to deliver a useful result. [FIPS 203](https://csrc.nist.gov/pubs/fips/203/final) · [FIPS 204](https://csrc.nist.gov/pubs/fips/204/final) · [CIRG assessment](https://cirg.org/statements/1/)

**IBM Fez decision — hold at zero spend.** These three-wire gates test a finite truth table and the order in which a classical runner tries candidates. An exact CPU checker already answers both questions. A Fez run would answer a different, physical question about mapped circuit depth and output errors. A follow-up could justify one owner-approved synthetic job if offline transpilation first produces a pinned native circuit, layout, simulator result, and circuit digest. Freeze eight preparations per circuit, identity as a noise control, the shot allocation, and the per-input output success threshold before approval. Request a hard usage and spend cap from the owner's actual plan with the quoted maximum, a single submission, and zero retries. A hardware result would report mappings, shots, and per-input measurement error. [IBM compute resources](https://quantum.cloud.ibm.com/computers?system=ibm_fez)

## Complete substitution-box enumeration

The producer visits permutations in increasing lexicographic order. Its DDT uses four unordered pairs per nonzero difference, contributing two counts per pair. The checker enumerates by factoradic unranking, evaluates differences over all ordered pairs, and independently checks the complete stream.

| Maximum DDT cell | Maximum raw absolute Walsh amplitude | Permutations |
| ---: | ---: | ---: |
| 2 | 4 | 10,752 |
| 4 | 8 | 18,816 |
| 8 | 8 | 10,752 |

Both visited and unique counts are **40,320**. For Walsh, the producer uses a fast Walsh transform of each nonzero output component. The checker uses the Hamming distance between input and output parities, computing `abs(8 - 2*distance)` for every pair of nonzero masks. Raw amplitudes 4 and 8 correspond to absolute correlations 1/2 and 1. For the identity table, all eight ordered differences in row `a` land in column `a`, and equal nonzero masks give a Walsh sum of 8. The nonlinear fixture `[0,1,2,4,3,6,7,5]` has DDT maximum 2 and raw Walsh maximum 4.

## Frozen circuit search

Wire `i` has weight `2**i`. NOT `X(t)` flips its target. Controlled-NOT `CX(c,t)` flips it if its positive control is set. Toffoli `CCX(c1,c2,t)` flips it if both positive controls are set. All wires within a gate are distinct. Controls of Toffoli are listed in ascending order. Each gate costs one, with three wires, zero ancillas, and at most eight gates. Depth schedules each gate at its earliest layer after all earlier gates that share any of its wires.

The identity accepts an empty circuit. The non-affine table was frozen by sorting the input labels 0 through 7 by SHA-256 of the ASCII string `nano-engine2-circuit-v1:<x>`. The resulting table is `[1,0,7,6,2,3,5,4]`. Its second difference at `0, 2, 4, 6` is nonzero. In execution order, a verified circuit is `X(0), CX(2,1), CCX(1,2,0), CX(1,2)`, with gate count 4 and depth 3. The checker evaluated all eight inputs. The minimum gate count is proven. The depth is that of the selected representative.

| Fully exhausted cheaper gate count | New tables |
| ---: | ---: |
| 0 | 1 |
| 1 | 12 |
| 2 | 102 |
| 3 | 625 |

The catalog keeps the first shortest representative of each labeled table. Equal tables have equal results after any common suffix, and retaining a shortest prefix preserves minimum gate count. Within a layer, ties follow the declared gate order in the producer. The checker computes reachable sets independently using Boolean wire simulation for the generators, checks each catalog circuit and its shortest length, and expands all 1,885 raw gate sequences across costs 0 through 3 to cross-check the four cheaper layers. The receipt records equivalent-prefix counts and digests for every layer. The checker also refuses deliberately reversed wire order, a removed gate, a non-permutation, and a changed metric.

## Policy comparison

All hard-target policies use the same 40,320 IDs and cumulative trial budgets of 128, 1,024, 4,096, 8,192, 16,384, and 40,320. Ordering starts from the same catalog with complete minimum-cost coverage prepared outside the timed runs. Policies see candidate IDs, public metadata and earlier trial feedback. The executor owns the circuit bytes, executes each trial through the direct checker, charges one trial, and rejects duplicate or missing IDs in an ordering. Cost order visits layer order and then the catalog's gate order. Seeded uniform uses Fisher–Yates with a SHA-256 counter and rejection sampling.

| Policy | Trials to first verified match | Trials to policy-local optimality proof |
| --- | ---: | ---: |
| Fixed cost | 1,031 | 1,031 |
| Uniform 17 | 13,551 | 40,319 |
| Uniform 29 | 17,122 | 40,267 |
| Uniform 43 | 33,478 | 40,205 |
| Uniform 61 | 24,810 | 40,315 |
| Uniform 97 | 12,764 | 40,087 |

Fixed cost has a known structural advantage on this single target because only 740 catalog entries have strictly lower cost than the answer. The uniform baselines sample the entire catalog. These results characterize this particular target and catalog. The first-match trial and the trial at which all cheaper candidates have been eliminated can differ widely.

Pass `--orderer module:callable` to add a trusted local orderer. It receives `(checkpoint, remaining_ids, prior_feedback, remaining_budget)` and returns the complete ordering of the remaining IDs. The `nano.mathbench.order-checkpoint.v1` checkpoint includes the target, spent trials, and read-only metadata mapping candidate IDs to `(gate_count, depth, first_gate)`. Public feedback entries are `(candidate_id, equal_output_count, matched)`. The executor consumes up to 512 picks per request, with an earlier refresh at a budget boundary. The remaining budget is measured in trials. Lane 1's watchdog checkpoint and feature schema need a circuit adapter before its policies can be compared here. No such public pinned adapter is included in the reference run.

Use `--timeout SECONDS` to apply a cooperative wall deadline per policy, including ordering. It is checked before a callback and between trials. An orderer must return before the runner can report. The last snapshot retains any incumbent, the lowest unexhausted cost layer, and the lowest layer still needed for an optimality claim.

## Receipt and replay

Candidate IDs and JSON digests follow the Nano convention of SHA-256 over compact sorted UTF-8 JSON. Circuit candidates have their own domain and this unsigned CPU receipt has schema `nano.mathbench.receipt.v1`.

- `sboxes.bin` contains lexicographic 10-byte rows, eight outputs followed by the maximum DDT cell and raw Walsh amplitude.
- `catalog.jsonl` contains compact canonical JSON followed by LF, one shortest circuit per table. Layer digests hash lexicographically sorted table arrays.
- `trials/` contains one file per policy with two-byte big-endian catalog ordinals in trial order. The checker verifies unique ordinals, baseline order, budget snapshots, incumbent, and the earliest proof trial.
- `receipt.json` binds the deterministic result, catalog, S-box stream, and trial prefixes by digest. The observations carry host-dependent telemetry outside the deterministic digest. The checker derives the finite claims separately and checks their reported digests.
