# Nano Engine 2 evidence retraction grammar

`evidence_retraction` is a bounded proposal language for an evidence-layer watchdog. An enumerator or model submits the same typed expression JSON. The compiler emits existing Nano Watchdog source and uses the installed compiler and admission profile. The expression receives numeric evidence comparisons and their presence bits. The three results are active, withdrawn, and indeterminate. The host maps active to no proposal, withdrawn to OBSERVE, and indeterminate to PAUSE. PAUSE is an evidence result here. Every proposal is handled by the caller's observe-only adapter.

The host supplies an authenticated prior fault and a proposed clearing observation, if present. It publishes factual comparisons individually. Target and generation equality compare the two observations. Origin equality uses the capture origin with the relay excluded. Scope is true only for a named target and unknown when the report has insufficient detail. Newer uses event time. A conflicting tie is unknown. Arrival after decision is false. Freshness uses inclusive age in milliseconds. Missing comparisons are unknown. A missing update gives arrived=false. Readiness means the earlier fault has the required fields, is in the decision window, and arrived on time.

`evidence_retraction_grammar.json` is the machine-readable grammar. The rectangular domain is 13,122 inputs. Candidate IDs are hashes of canonical expressions. The catalog carries ordered candidate IDs, expressions and costs. Receivers can verify the grammar and catalog hashes independently. Identical syntax and equivalent behavior are tracked separately. Qualification against raw timelines and semantic equivalence across the abstract domain are distinct.

## Public synthetic example

For a prior fault at `t=95,000` and authenticated healthy evidence at `t=99,000`, both about subject `alpha`, generation 1 and origin `sensor-a`, all eight comparisons are true at decision time `t=100,000` under an inclusive 10,000 ms window. The program with all eight comparisons proposes OBSERVE, meaning the earlier vote was withdrawn. Change only the recovery subject to `beta` and the same program leaves the fault active. Remove the generation from the purported recovery and the comparison yields indeterminate.

```shell
python -m nano.watchdog.evidence_retraction --catalog
python -m nano.watchdog.evidence_retraction --proposal '{"and":["target_equal"],"branches":["active","withdrawn","indeterminate"],"guard":"fault_ready"}'
```

The example proposal omits several comparisons to demonstrate the authoring interface. Its source is suitable for compilation as a negative control. The lowering uses only numeric literals 0 and 1. A JSON null belongs to the abstract input domain, and a zero presence bit expresses it in the frame. A missing native frame channel still follows Nano's ordinary input-unavailable path.
