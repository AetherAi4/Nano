"""Evaluator-side synthetic timelines frozen for the matched experiment."""
from dataclasses import replace

from .fixtures import Case, OBSERVE, PAUSE
from .policy import Checkpoint, Observation

SPLIT = "matched-sequential-advisories/v1"
RELATED = {
    "origin-field-lost-then-restored": "provenance-chain",
    "fresh-relay-after-stale-direct": "provenance-chain",
    "same-source-origin-switch": "provenance-chain",
    "source-field-lost-then-restored": "forwarder-chain",
    "forwarder-changes-between-reports": "forwarder-chain",
    "pending-correction": "receiver-timing",
    "arrival-order-disagrees-with-observation": "receiver-timing",
}


def load_matched_cases():
    # Each focal family has its own timeline mechanism and two siblings. The
    # common contract anchors require binding to target, generation and time.
    subject = "synthetic-edge"
    fault = Observation(subject, "target", "primary", 7, 100, 101,
                        "monitor", "local-sample", "fault")
    good = replace(fault, observation_time=111, receiver_arrival_time=112, state="healthy")
    next_good = replace(good, observation_time=121, receiver_arrival_time=122)
    pending_good = replace(next_good, receiver_arrival_time=131)
    relay = replace(next_good, source_identity="gateway")
    external = replace(next_good, evidence_origin="external-sample")
    missing_origin = replace(next_good, evidence_origin=None)
    missing_source = replace(next_good, source_identity=None)
    wrong_subject = replace(next_good, subject="synthetic-neighbor")
    aggregate = replace(next_good, scope="aggregate", target=None, resource_generation=None)
    old = replace(good, resource_generation=6)
    stale = replace(next_good, observation_time=99)
    future = replace(next_good, observation_time=123)
    withdrawal = replace(good, state="withdrawn")
    late_fault = replace(fault, observation_time=115, receiver_arrival_time=119)

    def checkpoint(reports, opening=fault):
        return Checkpoint(subject, "primary", 7, 130, (opening, *reports))

    def scenario(reports, expected, opening=fault):
        return checkpoint(reports, opening), expected

    families = (
        ("fresh-then-foreign-subject", "both",
         scenario((good, wrong_subject), PAUSE), scenario((good, next_good), OBSERVE)),
        ("aggregate-supersession", "neither",
         scenario((good, aggregate), PAUSE),
         scenario((replace(aggregate, receiver_arrival_time=113), next_good), OBSERVE)),
        ("pending-correction", "origin",
         scenario((old, pending_good), PAUSE),
         scenario((old, replace(pending_good, receiver_arrival_time=130)), OBSERVE)),
        ("reassertion-after-withdrawal", "source",
         scenario((withdrawal, next_good), OBSERVE), scenario((withdrawal, relay), PAUSE)),
        ("origin-field-lost-then-restored", "origin",
         scenario((good, missing_origin), PAUSE),
         scenario((replace(missing_origin, receiver_arrival_time=115), next_good), OBSERVE)),
        ("source-field-lost-then-restored", "source",
         scenario((good, missing_source), PAUSE),
         scenario((replace(missing_source, receiver_arrival_time=115), next_good), OBSERVE)),
        ("generation-regression-after-valid", "both",
         scenario((good, replace(next_good, resource_generation=6)), PAUSE),
         scenario((good, replace(next_good, resource_generation=8)), PAUSE)),
        ("arrival-order-disagrees-with-observation", "neither",
         scenario((good, stale), PAUSE), scenario((good, future), PAUSE)),
        ("fresh-relay-after-stale-direct", "origin",
         scenario((replace(good, observation_time=99), relay), OBSERVE),
         scenario((replace(good, observation_time=99),
                   replace(relay, evidence_origin="external-sample")), PAUSE)),
        ("recovery-precedes-newly-arrived-fault", "neither",
         scenario((good,), PAUSE, late_fault),
         scenario((good, next_good), OBSERVE, late_fault)),
        ("same-source-origin-switch", "both",
         scenario((good, external), PAUSE),
         scenario((replace(external, receiver_arrival_time=114), next_good), OBSERVE)),
        ("forwarder-changes-between-reports", "source",
         scenario((good, relay), PAUSE),
         scenario((replace(relay, receiver_arrival_time=114), next_good), OBSERVE)),
    )
    cases = []
    for family, binding, first, second in families:
        checks = (
            scenario((good,), OBSERVE),
            scenario((replace(good, target="sibling"),), PAUSE),
            scenario((aggregate,), PAUSE),
            scenario((old,), PAUSE),
            scenario((stale,), PAUSE),
            scenario((relay,), PAUSE if binding in ("source", "both") else OBSERVE),
            scenario((external,), PAUSE if binding in ("origin", "both") else OBSERVE),
        )
        for index, (focal, expected) in enumerate((first, second)):
            sibling = (second, first)[index]
            cases.append(Case(f"{family}/{index + 1}", RELATED.get(family, family), focal, expected,
                              (*checks, sibling)))
    return cases
