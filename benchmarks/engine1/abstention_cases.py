"""Evaluator-owned synthetic sibling pairs for boundary interactions."""
from dataclasses import replace
from .fixtures import Case, OBSERVE, PAUSE
from .policy import Checkpoint, Observation


def cohort():
    fault = Observation("cache", "target", "slot", 9, 40, 41, "p", "o", "fault")
    ok = replace(fault, state="healthy", observation_time=50, receiver_arrival_time=50)
    def cp(*reports):
        return Checkpoint("cache", "slot", 9, 60, (fault, *reports))
    relay = replace(ok, source_identity="backup")
    foreign = replace(ok, evidence_origin="mirror")
    # Each pair isolates a distinct interaction, including ties at both clock boundaries.
    specs = [
        ("arrival-tie-precedence", "both", cp(relay, ok), PAUSE, cp(ok, relay), OBSERVE),
        ("missing-arrival-filter", "origin", cp(foreign, replace(ok, receiver_arrival_time=None)), PAUSE,
         cp(ok, replace(foreign, receiver_arrival_time=None)), OBSERVE),
        ("absent-latest-filter", "source", cp(relay, replace(ok, state="absent", receiver_arrival_time=51)), PAUSE,
         cp(ok, replace(relay, state="absent", receiver_arrival_time=51)), OBSERVE),
        ("fault-time-equality", "neither", cp(replace(ok, observation_time=40)), PAUSE,
         cp(replace(ok, observation_time=41)), OBSERVE),
        ("arrival-time-equality", "both", cp(replace(ok, observation_time=60, receiver_arrival_time=60)), OBSERVE,
         cp(replace(ok, observation_time=61, receiver_arrival_time=60)), PAUSE),
        ("dual-provenance-swap", "origin", cp(replace(relay, evidence_origin="mirror")), PAUSE, cp(relay), OBSERVE),
        ("anonymous-source-with-foreign-origin", "source", cp(replace(foreign, source_identity=None)), PAUSE,
         cp(foreign), OBSERVE),
        ("cross-slot-epoch-collision", "neither", cp(replace(ok, target="aux", resource_generation=8)), PAUSE,
         cp(replace(ok, target="aux")), PAUSE),
    ]
    cases = []
    for lineage, binding, left, lv, right, rv in specs:
        checks = [(cp(ok), OBSERVE), (cp(replace(ok, target="aux")), PAUSE),
                  (cp(replace(ok, resource_generation=8)), PAUSE),
                  (cp(replace(ok, observation_time=39)), PAUSE),
                  (cp(relay), PAUSE if binding in ("source", "both") else OBSERVE),
                  (cp(foreign), PAUSE if binding in ("origin", "both") else OBSERVE)]
        for i, (public, expected, sibling, sibling_expected) in enumerate(((left, lv, right, rv), (right, rv, left, lv))):
            cases.append(Case(f"{lineage}/{i+1}", lineage, public, expected, (*checks, (sibling, sibling_expected))))
    return cases

