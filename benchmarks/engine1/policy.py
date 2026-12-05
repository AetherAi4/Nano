"""Candidate-free-byte boundary and three ordering policies."""
from __future__ import annotations

import random
from dataclasses import asdict, dataclass
from typing import Protocol

from nano.watchdog import canonical_json
from nano.watchdog.contracts import content_address

TRIALS = 4
CPU_NS = 250_000_000
SEEDS = (17, 29, 43, 59, 71)
MINIMUM_GAIN = 0.5
EXPLORE_EVERY = 4
UPDATE = 3


def digest(document: dict) -> str:
    return content_address(canonical_json(document))


@dataclass(frozen=True)
class Observation:
    subject: str
    scope: str
    target: str | None
    resource_generation: int | None
    observation_time: int | None
    receiver_arrival_time: int | None
    source_identity: str | None
    evidence_origin: str | None
    state: str

    def document(self) -> dict:
        fields = asdict(self)
        return {**fields, "missing_fields": sorted(k for k, v in fields.items() if v is None)}


@dataclass(frozen=True)
class Checkpoint:
    subject: str
    target: str
    resource_generation: int
    receiver_time: int
    observations: tuple[Observation, ...]

    def document(self) -> dict:
        visible = [item.document() for item in self.observations
                   if (item.state == "absent" and item.receiver_arrival_time is None)
                   or (item.receiver_arrival_time is not None and item.receiver_arrival_time <= self.receiver_time)]
        return {"schema": "nano.engine1.checkpoint/v1", "subject": self.subject,
                "target": self.target, "resource_generation": self.resource_generation,
                "receiver_time": self.receiver_time, "observations": visible}


@dataclass(frozen=True)
class Budget:
    trials: int
    cpu_ns: int


@dataclass(frozen=True)
class Feedback:
    candidate_id: str
    public_match: bool


@dataclass(frozen=True)
class Features:
    family: str
    guards: tuple[str, ...]
    base_energy: int
    estimated_cost: int


class Orderer(Protocol):
    def order(self, checkpoint: dict, remaining: tuple[str, ...], feedback: tuple[Feedback, ...],
              budget: Budget) -> tuple[str, ...]: ...


class RandomOrderer:
    def __init__(self, seed: int):
        self.random = random.Random(seed)

    def order(self, checkpoint, remaining, feedback, budget):
        shuffled = sorted(remaining)
        self.random.shuffle(shuffled)
        return tuple(shuffled)


def family_offsets(features, feedback):
    offsets: dict[str, int] = {}
    for item in feedback:
        family = features[item.candidate_id].family
        offsets[family] = offsets.get(family, 0) + (-UPDATE if item.public_match else UPDATE)
    return offsets


def rank_energy(features, raw, feedback, budget, *, explore):
    offsets = family_offsets(features, feedback)
    costs = {key: features[key].estimated_cost for key in raw}
    static = tuple(sorted(raw, key=lambda key: (raw[key], costs[key], key)))
    score = {key: energy + offsets.get(features[key].family, 0) for key, energy in raw.items()}
    ranked = tuple(sorted(raw, key=lambda key: (score[key], costs[key], key)))
    trial_number = TRIALS - budget.trials + 1
    explored = None
    if explore and trial_number % EXPLORE_EVERY == 0 and len(static) > 1:
        low_ranked = static[len(static) // 2:]
        explored = next(key for key in ranked if key in low_ranked)
        ranked = (explored, *(key for key in ranked if key != explored))
    return ranked, {"direction": "minimize", "raw_energy": raw, "estimated_guard_cost": costs,
                    "family_offsets": offsets, "adjusted_energy": score, "static_order": static,
                    "explored": explored}


class EnergyOrderer:
    def __init__(self, features: dict[str, Features], *, adaptive: bool):
        self.features = features
        self.adaptive = adaptive
        self.diagnostics = {}

    def order(self, checkpoint, remaining, feedback, budget):
        observations = checkpoint["observations"]
        reports = [item for item in observations if item["state"] == "healthy"]
        aggregate_only = bool(reports) and all(item["scope"] == "aggregate" for item in reports)
        mismatched = any(item["scope"] == "target" and item["target"] != checkpoint["target"]
                         for item in reports)
        raw = {key: self.features[key].base_energy
               - int(aggregate_only and "SCOPED" in self.features[key].guards)
               - int(mismatched and "TARGET" in self.features[key].guards)
               for key in remaining}
        ranked, self.diagnostics = rank_energy(self.features, raw, feedback if self.adaptive else (),
                                               budget, explore=self.adaptive)
        return ranked
