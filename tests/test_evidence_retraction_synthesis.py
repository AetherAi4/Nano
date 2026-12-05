"""Public synthetic interface and installed Nano lowering controls."""
from itertools import product

import pytest

from nano.runtime import SignalFrame
from nano.watchdog import evaluate_watchdog
from nano.watchdog.evidence_retraction import (
    PREDICATES, PROPOSALS, admit, catalog, channels, enumerate_proposals, parse_proposal,
)


def test_canonical_grammar_and_catalog():
    data = catalog()
    proposals = enumerate_proposals()
    assert len(proposals) == len({item["id"] for item in data["candidates"]}) == 3075
    assert [p.cost for p in proposals] == sorted(p.cost for p in proposals)
    expression = {"and": ["target_equal", "fresh", "fresh"],
                  "branches": ["active", "withdrawn", "indeterminate"], "guard": "fault_ready"}
    assert parse_proposal(expression).predicates == ("fresh", "target_equal")
    expression["and"] = ["unexpected"]
    with pytest.raises(ValueError):
        parse_proposal(expression)


@pytest.mark.parametrize("left,right,ready", product((False, True, None), (False, True, None), (False, True)))
def test_nano_lowering(left, right, ready):
    proposal = parse_proposal({"and": ["fresh", "target_equal"],
                               "branches": ["active", "withdrawn", "indeterminate"],
                               "guard": "fault_ready"})
    facts = dict.fromkeys(PREDICATES, True)
    facts.update(fresh=left, target_equal=right)
    artifact = admit(proposal.expression)
    frame = SignalFrame(timestamps=(100,), signals=channels(artifact, fault_ready=ready, facts=facts))
    receipt = evaluate_watchdog(artifact, frame, created_at=100000)
    assert receipt.input_state == "OK"
    assert receipt.ir_hash == artifact.canonical_ir_hash
    prediction = proposal.predict(fault_ready=ready, facts=facts)
    action = PROPOSALS[prediction]
    assert [intent.action for intent in receipt.proposed_intents] == ([action] if action else [])
