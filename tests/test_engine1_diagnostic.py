"""Regression tests for the diagnostic observation and budget contract."""
import json

import pytest

from benchmarks.engine1.diagnostic import MAX_MS, SEED, Session, read_message
from benchmarks.engine1.development import supervise


def test_prediction_precedes_result_and_records_reversal():
    session = Session("nano", SEED, "warm_browser_succeeds")
    prediction = session.next_event()
    assert prediction["check_id"] == "cache_readback"
    assert prediction["provisional_diagnosis"] == "fresh_access"
    assert prediction["competing_explanation"] == "cache_only_continuity"
    assert prediction["would_reverse"] == "cache_only"
    with pytest.raises(ValueError):
        session.next_event()
    assert session.observe("cache_only")["status"] == "observed"
    assert session.next_event()["diagnosis"] == "cache_only_continuity"


def test_unavailability_and_timeout_charge_without_claiming_cause():
    session = Session("nano", SEED, "landing_200_deadline_missed")
    assert session.next_event()["check_id"] == "edge_phase"
    unavailable = session.observe("unavailable")
    assert unavailable["charged_ms"] == 1_250
    assert session.next_event()["check_id"] == "origin_phase"
    timeout = session.observe("timeout")
    assert timeout["charged_ms"] == 2_100
    while (step := session.next_event())["type"] == "prediction":
        session.observe("timeout")
    assert step["diagnosis"] is None
    assert step["elapsed_ms"] <= MAX_MS


def test_siblings_get_the_same_first_prediction():
    edge = supervise("nano", SEED, "landing_200_deadline_missed", {"edge_phase": "deadline_consumed"})
    origin = supervise("nano", SEED, "landing_200_deadline_missed", {"origin_phase": "deadline_consumed"})
    assert edge["exit"] == origin["exit"] == 0
    assert edge["events"][0] == origin["events"][0]
    assert edge["final"]["diagnosis"] == "edge_admission_delay"
    assert origin["final"]["diagnosis"] == "origin_service_delay"
    assert json.loads(bytes.fromhex(edge["stdout_hex"]).splitlines()[0])["type"] == "prediction"


@pytest.mark.parametrize("extra", [', "case_id":"d1"', ', "symptom":"no_current_activity"'])
def test_worker_refuses_identity_or_duplicate_members(monkeypatch, extra):
    import io
    import sys

    line = ('{"symptom":"no_current_activity"' + extra + '}\n').encode("ascii")
    monkeypatch.setattr(sys, "stdin", io.TextIOWrapper(io.BytesIO(line)))
    with pytest.raises(ValueError):
        read_message(("symptom",))
