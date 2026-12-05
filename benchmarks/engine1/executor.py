"""The executor owns source, checked Nano IR, and verification."""
from __future__ import annotations

from dataclasses import dataclass

from nano.compiler import tokenize
from nano.runtime import MarketFrame
from nano.watchdog import (BOOLEAN_DOMAIN, WatchdogSignalSpecV1, WatchdogState,
                           compile_watchdog, evaluate_watchdog, replay_watchdog)

from .policy import Features, digest

GUARDS = ("HEALTHY", "SCOPED", "TARGET", "GENERATION", "IN_TIME", "ORIGIN", "SOURCE")
CORE = GUARDS[:5]
TEMPLATES = (
    ("health", 0, ("HEALTHY",)),
    ("health", 1, ("HEALTHY", "SCOPED")),
    ("health", 2, ("HEALTHY", "SCOPED", "TARGET")),
    ("identity", 3, (*CORE, "SOURCE")),
    ("core", 4, CORE),
    ("identity", 5, (*CORE, "ORIGIN")),
    ("identity", 6, GUARDS),
    ("core", 7, ("HEALTHY", "SCOPED", "TARGET", "GENERATION")),
    ("core", 8, ("HEALTHY", "SCOPED", "TARGET", "IN_TIME")),
    ("health", 9, ("HEALTHY", "IN_TIME")),
)
SIGNALS = tuple(WatchdogSignalSpecV1(name, "boolean", "engine1 synthetic projection", True,
                                     1000, f"Synthetic predicate {name}.", BOOLEAN_DOMAIN)
                for name in GUARDS)


def candidate_document(artifact) -> dict:
    return {"schema": "nano.engine1.checked-candidate/v1",
            "ir": artifact.module.to_dict(include_hash=False),
            "signal_projection": "nano.engine1.watchdog-projection/v1"}


def compile_candidate(guards):
    condition = " and ".join(f"{guard} == 1" for guard in guards)
    source = ("strategy Recovery {\n agent OpsDesk\n every 1m {\n"
              f" if {condition} {{\n observe()\n }} else {{\n pause()\n }}\n }}\n}}\n")
    artifact = compile_watchdog(source, watchdog_id="engine1-recovery", revision=1,
                                signals=SIGNALS, risk_class="synthetic-advisory")
    return source, artifact


def catalog():
    artifacts, features = {}, {}
    for family, energy, guards in TEMPLATES:
        source, artifact = compile_candidate(guards)
        key = digest(candidate_document(artifact))
        if key in artifacts:
            raise ValueError(f"duplicate checked candidate {key}")
        artifacts[key] = (source, artifact)
        features[key] = Features(family, guards, energy, len(guards))
    return artifacts, features


def frame_of(checkpoint: dict) -> MarketFrame:
    """Project one latest chronologically ordered advisory into bounded Nano operands."""
    now = checkpoint["receiver_time"]
    arrivals = [item for item in checkpoint["observations"]
                if item["receiver_arrival_time"] is not None and item["state"] != "absent"]
    fault = next(item for item in arrivals if item["state"] == "fault")
    report = max(arrivals, key=lambda item: item["receiver_arrival_time"])
    observed = report["observation_time"]
    values = (
        report["state"] == "healthy" and report["subject"] == checkpoint["subject"],
        report["scope"] == "target",
        report["target"] == checkpoint["target"],
        report["resource_generation"] == checkpoint["resource_generation"],
        observed is not None and fault["observation_time"] < observed <= report["receiver_arrival_time"] <= now,
        report["evidence_origin"] is not None and report["evidence_origin"] == fault["evidence_origin"],
        report["source_identity"] is not None and report["source_identity"] == fault["source_identity"],
    )
    return MarketFrame(timestamps=(now,), signals={key: (int(value),) for key, value in zip(GUARDS, values)})


@dataclass(frozen=True)
class CheckResult:
    decision: str
    receipt_digest: str


def examine(artifact, checkpoint: dict, *, replay: bool) -> CheckResult:
    receipt = evaluate_watchdog(artifact, frame_of(checkpoint))
    if replay:
        replay_watchdog(artifact, receipt)
    intents = receipt.proposed_intents
    action = intents[0].action if receipt.input_state == WatchdogState.OK and len(intents) == 1 else "INVALID"
    return CheckResult(action, digest(receipt.to_dict()))


def try_candidate(entry, checkpoint, expected_public, hidden_checks):
    source, artifact = entry
    public = examine(artifact, checkpoint, replay=True)
    match = public.decision == expected_public
    verified = match and all(examine(artifact, check, replay=True).decision == expected
                             for check, expected in hidden_checks)
    return {"public_decision": public.decision, "public_match": match, "verified": verified,
            "receipt_digest": public.receipt_digest, "checked_ir": artifact.canonical_ir_hash,
            "lexer_tokens": len(tokenize(source))}
