"""Small regression controls for the offline benchmark contracts."""

import pytest

from nano_mathbench import benchmark, checker, policies
from nano_mathbench.contract import FIXTURES, TARGETS, candidate_id, seeded_uniform


def entry(gates):
    return {"id": candidate_id(gates), "gates": gates, "depth": benchmark.depth(gates)}


def test_sbox_conventions():
    expected = {"identity": (8, 8), "nonlinear": (2, 4)}
    for name, table in FIXTURES.items():
        assert benchmark.metrics(table) == checker.metrics(table) == expected[name]


def test_known_answer_and_corruption():
    gates = [("X", 0), ("CX", 2, 1), ("CCX", 1, 2, 0), ("CX", 1, 2)]
    assert checker.check_circuit(gates, TARGETS["nonaffine"]) == TARGETS["nonaffine"]
    assert benchmark.depth(gates) == checker.depth(gates) == 3
    assert [item["status"] for item in checker.corruption_controls()] == ["REFUSED"] * 4
    with pytest.raises(checker.CheckError, match="INVALID_GATE"):
        checker.circuit([(["X"], 0)])


def test_policy_interface_and_budget():
    identity, other = entry([]), entry([("X", 0)])
    catalog = {candidate["id"]: candidate for candidate in (identity, other)}
    calls = []

    def orderer(checkpoint, remaining, feedback, remaining_budget):
        calls.append((checkpoint["trials_spent"], remaining, feedback, remaining_budget))
        assert checkpoint["schema"] == "nano.mathbench.order-checkpoint.v1"
        return tuple(reversed(remaining))

    receipt, _, trace = policies.run_policy(catalog, "identity", (1, 2), orderer)
    assert [call[-1] for call in calls] == [2, 1]
    assert calls[1][2] == ((other["id"], 0, False),)
    assert receipt["budgets"][0]["incumbent"] is None
    assert receipt["budgets"][0]["lowest_unresolved_cost_layer"] == 0
    assert receipt["trials_to_first_match"] == receipt["trials_to_optimality_proof"] == 2
    assert receipt["budgets"][-1]["exhausted"]
    assert trace == b"\x00\x01\x00\x00"

    with pytest.raises(ValueError, match="exactly once"):
        policies.run_policy(catalog, "identity", (1,), lambda *args: [other["id"]] * 2)


def test_timeout_reports_incumbent_and_remaining_layer(monkeypatch):
    identity, other = entry([]), entry([("X", 0)])
    catalog = {candidate["id"]: candidate for candidate in (identity, other)}
    ticks = iter([0, 0, 0, 0, 0, 1, 1, 1])
    monkeypatch.setattr(policies.time, "perf_counter", lambda: next(ticks))
    result, _, _ = policies.run_policy(catalog, "identity", (2,), policies.fixed_cost, timeout=1)
    snapshot = result["budgets"][0]
    assert result["status"] == "TIMEOUT"
    assert snapshot["incumbent"]["gates"] == []
    assert snapshot["lowest_unexhausted_cost_layer"] == 1
    assert snapshot["lowest_unresolved_cost_layer"] is None


def test_uniform_seed_portability():
    assert seeded_uniform(range(8), 17) == seeded_uniform(list(range(8)), 17)
    assert sorted(seeded_uniform(range(8), 17)) == list(range(8))
