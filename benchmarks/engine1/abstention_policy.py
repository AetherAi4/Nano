"""Public-feedback-only policy for the four matched arms."""
from random import Random

from .policy import Feedback, digest, rank_energy


def feedback_decision(arm, latest):
    if latest is None:
        return "ABSTAIN", "INITIAL", None
    ref = latest["receipt_digest"]
    if arm in ("N", "R0"):
        return "ABSTAIN", "CONTROL", ref
    if arm == "A" and latest["public_match"]:
        return "ABSTAIN", "MATCH_UNVERIFIED", ref
    return "APPLY_UPDATE", "FAMILY_UPDATE", ref


class TrialOrder:
    def __init__(self, arm, features, seed):
        if arm not in ("R0", "R1", "N", "A"):
            raise ValueError(arm)
        ids = sorted(features)
        Random(seed).shuffle(ids)
        self.positions = {key: i for i, key in enumerate(ids)}
        self.features = features
        self.arm = arm
        self.retained = []

    def choose(self, remaining, latest, budget):
        # Only completed unverified trials reach this interface.
        action, reason, ref = feedback_decision(self.arm, latest)
        raw = {k: self.positions[k] for k in remaining}
        previous = self.retained if action == "APPLY_UPDATE" else ()
        before, _ = rank_energy(self.features, raw, previous, budget, explore=False)
        if action == "APPLY_UPDATE":
            self.retained.append(Feedback(latest["candidate_id"], latest["public_match"]))
        active = self.retained if action == "APPLY_UPDATE" else ()
        after, _ = rank_energy(self.features, raw, active, budget, explore=False)
        final, info = rank_energy(self.features, raw, active, budget, explore=self.arm != "R0")
        return final, dict(decision=action, reason=reason, public_feedback_ref=ref,
                           pre_order_digest=digest({"ids": before}), post_order_digest=digest({"ids": after}),
                           exploration=info["explored"], selected_id=final[0])

