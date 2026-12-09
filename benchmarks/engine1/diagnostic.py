"""Read-only Lane 3 diagnostic chooser and streaming observation boundary."""
from __future__ import annotations

import json
import sys
from dataclasses import asdict, dataclass

from .abstention_policy import TrialOrder, feedback_decision
from .policy import TRIALS, Budget, Features, Feedback, RandomOrderer, digest, rank_energy


ARMS = ("incumbent", "fixed", "random", "nano")
SEED = 31971
MAX_CHECKS = TRIALS
MAX_MS = 6_000
MAX_BROWSER_MS = 4_000
UNOBSERVED = ("unavailable", "timeout")


@dataclass(frozen=True)
class Check:
    family: str
    elapsed_ms: int
    timeout_ms: int
    browser: bool
    branches: tuple[str, ...]


# Catalog order is the fixed checklist. Availability is only learned by paying
# for the check. Timing is a charge, separate from the diagnosis observation.
CHECKS = {
    "frontdoor": Check("http", 400, 600, True, ("reachable",)),
    "cache_readback": Check("cache", 750, 1_250, False, ("cache_only", "unknown")),
    "edge_phase": Check("phases", 1_250, 1_700, False, ("deadline_consumed", "unknown")),
    "binding_readback": Check("identity", 900, 1_200, False, ("current_quiet", "unknown")),
    "fresh_dependency": Check("cache", 2_000, 2_700, True, ("fresh", "unknown")),
    "heartbeat_identity": Check("identity", 700, 1_200, False, ("old_generation", "unknown")),
    "origin_phase": Check("phases", 1_600, 2_100, False, ("deadline_consumed", "unknown")),
}

# An exclusive branch is positive, scoped evidence. Unknown, unavailable,
# or an unrelated observation is never used as evidence for a rival cause.
PROFILES = {
    "landing_200_deadline_missed": (
        ("edge_admission_delay", "edge_phase", "deadline_consumed"),
        ("origin_service_delay", "origin_phase", "deadline_consumed"),
    ),
    "warm_browser_succeeds": (
        ("fresh_access", "fresh_dependency", "fresh"),
        ("cache_only_continuity", "cache_readback", "cache_only"),
    ),
    "no_current_activity": (
        ("current_host_quiet", "binding_readback", "current_quiet"),
        ("old_enrollment_heartbeat", "heartbeat_identity", "old_generation"),
    ),
}

FEATURES = {key: Features(spec.family, (), 0, spec.elapsed_ms) for key, spec in CHECKS.items()}


def charge(check_id, observation):
    spec = CHECKS[check_id]
    elapsed = spec.timeout_ms if observation == "timeout" else spec.elapsed_ms
    return elapsed, elapsed if spec.browser else 0


class Session:
    """One first attempt. Only a symptom and one paid observation enter."""

    def __init__(self, arm, seed, symptom):
        if arm not in ARMS or symptom not in PROFILES:
            raise ValueError("unknown arm or initial symptom")
        self.arm = arm
        self.profile = PROFILES[symptom]
        self.symptom = symptom
        self.orderer = TrialOrder("R1", FEATURES, seed) if arm == "incumbent" else RandomOrderer(seed)
        self.rows = []
        self.selected = None
        self.latest = None
        self.retained = []
        self.diagnosis = None
        self.elapsed_ms = self.browser_ms = 0

    def next_event(self):
        if self.selected is not None:
            raise ValueError("the selected check needs an observation")
        remaining = tuple(
            key for key, spec in CHECKS.items()
            if key not in {row["check_id"] for row in self.rows}
            and self.elapsed_ms + spec.timeout_ms <= MAX_MS
            and self.browser_ms + spec.timeout_ms * spec.browser <= MAX_BROWSER_MS
        )
        if self.diagnosis is not None or len(self.rows) == MAX_CHECKS or not remaining:
            return {"type": "final", "diagnosis": self.diagnosis,
                    "abstention": None if self.diagnosis else "insufficient_evidence",
                    "checks_used": len(self.rows), "elapsed_ms": self.elapsed_ms,
                    "browser_ms": self.browser_ms,
                    "time_to_decisive_ms": self.elapsed_ms if self.diagnosis else None}
        budget = Budget(MAX_CHECKS - len(self.rows), 0)
        detail = None
        if self.arm == "incumbent":
            order, detail = self.orderer.choose(remaining, self.latest, budget)
        elif self.arm == "random":
            order = self.orderer.order({}, remaining, (), budget)
        elif self.arm == "fixed":
            order = remaining
        else:
            action, reason, ref = feedback_decision("A", self.latest)
            if action == "APPLY_UPDATE":
                self.retained.append(Feedback(self.latest["candidate_id"], self.latest["public_match"]))
            # Each exclusive branch has equal credit. Use the ranker's existing
            # cost tie-break and feedback adjustment in the diagnostic domain.
            decisive = {key for _, key, _ in self.profile}
            raw = {key: 0 if key in decisive else 10 for key in remaining}
            order, _ = rank_energy(FEATURES, raw, tuple(self.retained), budget, explore=False)
            detail = {"decision": action, "reason": reason, "public_feedback_ref": ref}
        self.selected = order[0]
        spec = CHECKS[self.selected]
        lead, rival = self.profile
        return {"type": "prediction", "step": len(self.rows) + 1, "check_id": self.selected,
                "provisional_diagnosis": lead[0], "competing_explanation": rival[0],
                "predicted_observations": {
                    cause: [branch] if self.selected == key else
                    [value for value in spec.branches
                     if value not in {answer for _, probe, answer in self.profile if probe == self.selected}]
                    for cause, key, branch in self.profile},
                "inconclusive_observations": ["unknown", *UNOBSERVED],
                "would_reverse": rival[2] if self.selected == rival[1] else None,
                "cost_if_available_ms": spec.elapsed_ms, "timeout_ms": spec.timeout_ms,
                "feedback": detail}

    def observe(self, observation):
        key = self.selected
        if key is None or observation not in (*CHECKS[key].branches, *UNOBSERVED):
            raise ValueError("observation outside the permitted branches")
        elapsed, browser = charge(key, observation)
        self.elapsed_ms += elapsed
        self.browser_ms += browser
        row = {"type": "observed", "step": len(self.rows) + 1, "check_id": key,
               "status": observation if observation in UNOBSERVED else "observed",
               "observation": observation, "charged_ms": elapsed, "charged_browser_ms": browser,
               "elapsed_ms": self.elapsed_ms, "browser_ms": self.browser_ms}
        self.rows.append(row)
        self.selected = None
        self.diagnosis = next((cause for cause, probe, branch in self.profile
                               if (probe, branch) == (key, observation)), None)
        self.latest = None if observation in UNOBSERVED else {
            "receipt_digest": digest(row), "candidate_id": key,
            "public_match": key in {probe for _, probe, _ in self.profile},
        }
        return row


def catalog():
    return {key: asdict(check) for key, check in CHECKS.items()}


def read_message(fields):
    line = sys.stdin.buffer.readline(1_025)
    if not line.endswith(b"\n") or len(line) > 1_024:
        raise ValueError("missing or oversized protocol message")
    pairs = json.loads(line, object_pairs_hook=list)
    if not isinstance(pairs, list) or any(not isinstance(pair, tuple) for pair in pairs):
        raise ValueError("expected a protocol object")
    if sorted(key for key, _ in pairs) != sorted(fields):
        raise ValueError("protocol fields differ from the observation contract")
    return dict(pairs)


def emit(event):
    print(json.dumps(event, sort_keys=True, separators=(",", ":")), flush=True)


def worker(arm, seed):
    start = read_message(("symptom",))
    if not isinstance(start["symptom"], str):
        raise ValueError("invalid symptom")
    session = Session(arm, seed, start["symptom"])
    while True:
        event = session.next_event()
        emit(event)
        if event["type"] == "final":
            return
        result = read_message(("observation",))["observation"]
        if not isinstance(result, str):
            raise ValueError("invalid observation")
        emit(session.observe(result))


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("usage: python -m benchmarks.engine1.diagnostic ARM SEED")
    worker(sys.argv[1], int(sys.argv[2]))
