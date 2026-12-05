# Nano Engine 1

Run from the Nano source checkout with CPython 3.13.5:

```sh
python -m benchmarks.engine1.replay --split heldout --output engine1-trace.json
```

The trace includes the fixed configuration, catalog and split digests, versioned checkpoints, every ordering delivered to the consumer, executed IDs, public decisions, replayed-watchdog receipt digests, rank changes and paired case-and-seed outcomes. CPU and elapsed time are observations from the replay host. A first solve of `null` is a miss. Timeouts stay in the denominator. The [preregistration](PREREG.md) defines the primary budget and adoption gate.

See the [recorded results and paired first solves](RESULTS.md).

## Code and ownership

| Component | Pinned source and entry point |
| --- | --- |
| Architecture | [Predator PR #66](https://github.com/AetherAi4/Predator/pull/66), merge `3eef986f5f60f3b450fe2af77444547857819ca4` |
| Historical energy tokenizer and trial loop | AetherAi4/AETHER-PREDATOR-M `26d178134d60b457c412eae6a3f05dc898194b7a`, `model.pm1.nano_energy.tokenizer` and `model.pm1.nano_energy.lockpick`. The later tokenizer and classical search experiments are documented in the public Predator research record. |
| Historical model consumer | AetherAi4/AETHER-PREDATOR-M `6572626ee9f8517f0679016defadff0e9ec31a85`, `model.pm1.runners.trace_run seated` and underlying `model.pm1.train.lora9b.model_generator` |
| Checked program and replay | [AetherAi4/Nano base](https://github.com/AetherAi4/Nano/commit/a1884e4fbbcb5bf6f4345e5856d0ce1348d8764d), `nano.compiler.tokenize`, `nano.watchdog.compile_watchdog`, `evaluate_watchdog` and `replay_watchdog` |
| Host integration | AetherAi4/AETHER-PREDATOR-M `ff464f240148437f47fd6df7b8040bdb435749eb`, `predator.gen4_defense.watchdog.evaluate_local_watchdog` |

The research tokenizer works on PL1 code-review stalls. This benchmark tokenizes the defensive evidence into an explicit checkpoint and ranks a frozen set of Nano watchdog programs. Candidate identity hashes the versioned checked Nano IR and projection contract with Nano's canonical encoder. The executor uses the regular lexer and compiler, runs the selected IR through the Watchdog profile, and replays its receipt. The fixture verifier checks the proposed `PAUSE` or `OBSERVE` against the evaluator's intent table, including counterexamples. These are offline intent proposals over invented observations.

The versioned checkpoint retains target and resource generation, observation and receiver times, the reporting source, the underlying evidence origin, and explicit missing fields. A withdrawal is an event. An absence is an explicit missing observation. The projection uses the most recently arrived advisory in each synthetic timeline. The supplied timelines have exactly one known fault and bounded, distinct arrival times. The scope and generation pairing tests demonstrate the limits of a plane-level report.

A replacement `Orderer` can be passed to `run_orderer`. Its four inputs contain only the versioned checkpoint, remaining IDs, prior public feedback and remaining budget. The executor retains source, compiled programs and verification. Case lineage and counterexamples remain evaluator-side. The public development cases and held-out fixture authoring are inspectable for replay. The experiment uses a lineage split and an interface boundary, with fixture authorship shared by the implementation.

## Optional model replay

Add `--model-allocation local-allocation.json` to the command to use the existing Model 1 generator on an approved local allocation. The local JSON takes `checkout`, `model_dir`, `model_tree_sha256`, and `allocation_ref` fields. The model-directory digest is SHA-256 over canonical JSON mapping every relative file path to its lowercase SHA-256 hex. The bridge checks the checkout pin, model digest, and allocation reference, then requests offline greedy generation. The same ordered slate goes to the model. A reply must match a supplied candidate ID and the trace records its selection, token counts, and inference wall time.
