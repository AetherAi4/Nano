"""Evaluator-side fixture authoring and explicit expected intent tables."""
from dataclasses import dataclass, replace

from .policy import Checkpoint, Observation, digest

OBSERVE = "OBSERVE"
PAUSE = "PAUSE"


@dataclass(frozen=True)
class Case:
    name: str
    lineage: str
    checkpoint: Checkpoint
    expected: str
    checks: tuple[tuple[Checkpoint, str], ...]


def scenarios(subject):
    fault = Observation(subject, "target", "a", 2, 10, 11, "direct", "sensor", "fault")
    healthy = replace(fault, observation_time=15, receiver_arrival_time=16, state="healthy")
    withdrawn = replace(healthy, observation_time=17, receiver_arrival_time=18, state="withdrawn")
    absent = Observation(subject, "target", "a", 2, None, None, None, None, "absent")
    reports = {
        "same": (healthy,),
        "other": (replace(healthy, target="b"),),
        "aggregate": (replace(healthy, scope="aggregate", target=None, resource_generation=None),),
        "old_generation": (replace(healthy, resource_generation=1),),
        "late_arrival": (replace(healthy, receiver_arrival_time=21),),
        "old_observation": (replace(healthy, observation_time=9),),
        "clock_ahead": (replace(healthy, observation_time=17),),
        "relay": (replace(healthy, source_identity="relay"),),
        "other_origin": (replace(healthy, evidence_origin="unbound"),),
        "unknown_origin": (replace(healthy, evidence_origin=None),),
        "unknown_generation": (replace(healthy, resource_generation=None),),
        "withdrawn": (healthy, withdrawn),
        "absent": (absent,),
    }
    return {name: Checkpoint(subject, "a", 2, 20, (fault, *sequence))
            for name, sequence in reports.items()}


def _lineage(name, focal, *, relay, origin, optional_controls=()):
    checkpoints = scenarios("service-route")
    expected = {"same": OBSERVE, "other": PAUSE, "aggregate": PAUSE, "old_generation": PAUSE,
                "old_observation": PAUSE, "clock_ahead": PAUSE, "late_arrival": PAUSE,
                "relay": relay, "other_origin": origin, "unknown_origin": origin,
                "withdrawn": PAUSE, "absent": PAUSE, "unknown_generation": PAUSE}
    controls = ("same", "other", "aggregate", "old_generation", "old_observation", *optional_controls,
                "relay", "other_origin")
    return [Case(f"{name}/{index + 1}", name, checkpoints[key], expected[key],
                 tuple((checkpoints[control], expected[control]) for control in controls if control != key))
            for index, key in enumerate(focal)]


def load_split(split):
    if split == "dev":
        return [*_lineage("first-pair", ("same", "other"), relay=OBSERVE, origin=PAUSE),
                *_lineage("second-pair", ("same", "aggregate"), relay=PAUSE, origin=PAUSE)]
    if split != "heldout":
        raise ValueError(f"unknown split: {split}")
    return [*_lineage("receiver-cutoff", ("late_arrival", "same"), relay=OBSERVE, origin=OBSERVE,
                      optional_controls=("late_arrival", "clock_ahead")),
            *_lineage("epoch-rollover", ("old_generation", "unknown_generation"), relay=OBSERVE, origin=PAUSE,
                      optional_controls=("unknown_generation", "unknown_origin")),
            *_lineage("forwarded-evidence", ("relay", "other_origin"), relay=OBSERVE, origin=PAUSE),
            *_lineage("direct-publisher", ("relay", "other_origin"), relay=PAUSE, origin=OBSERVE),
            *_lineage("missing-readout", ("withdrawn", "absent"), relay=OBSERVE, origin=OBSERVE,
                      optional_controls=("withdrawn", "absent")),
            *_lineage("bound-publisher", ("other", "aggregate"), relay=PAUSE, origin=PAUSE,
                      optional_controls=("clock_ahead", "withdrawn"))]


def split_digest(split, cases):
    def record(checkpoint):
        return {**checkpoint.document(), "observations": [item.document() for item in checkpoint.observations]}

    return digest({"split": split, "cases": [
        {"case": case.name, "lineage": case.lineage, "checkpoint": record(case.checkpoint),
         "expected": case.expected, "checks": [[record(checkpoint), expected]
                                                for checkpoint, expected in case.checks]}
        for case in cases]})
