"""Matched starts for the offline Engine 1 experiment."""
from random import Random

from .policy import EnergyOrderer, rank_energy

ARMS = ("R0", "R1", "H0", "H1")
CONTROLS = ("R1_NEUTRAL", "H1_NEUTRAL")


class PermutationOrderer:
    def __init__(self, features, seed, *, adaptive):
        self.features = features
        self.random = Random(seed)
        self.adaptive = adaptive
        self.positions = {}
        self.diagnostics = {}

    def order(self, checkpoint, remaining, feedback, budget):
        if not self.positions:
            shuffled = sorted(remaining)
            self.random.shuffle(shuffled)
            self.positions = {key: rank for rank, key in enumerate(shuffled)}
        raw = {key: self.positions[key] for key in remaining}
        ranked, self.diagnostics = rank_energy(self.features, raw, feedback if self.adaptive else (),
                                               budget, explore=self.adaptive)
        return ranked


class NeutralOrderer:
    def __init__(self, inner):
        self.inner = inner

    @property
    def diagnostics(self):
        return self.inner.diagnostics

    def order(self, checkpoint, remaining, feedback, budget):
        return self.inner.order(checkpoint, remaining, (), budget)


def matched_policy(arm, seed, features):
    base = arm.removesuffix("_NEUTRAL")
    if arm not in (*ARMS, *CONTROLS):
        raise ValueError(f"unknown arm: {arm}")
    adaptive = base.endswith("1")
    policy = (PermutationOrderer(features, seed, adaptive=adaptive) if base.startswith("R")
              else EnergyOrderer(features, adaptive=adaptive))
    return NeutralOrderer(policy) if arm in CONTROLS else policy
