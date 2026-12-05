from dataclasses import replace
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from benchmarks.engine1.executor import candidate_document, catalog, compile_candidate, examine
from benchmarks.engine1.fixtures import OBSERVE, PAUSE, load_split, scenarios
from benchmarks.engine1.model import model_replay
from benchmarks.engine1.policy import Budget, CPU_NS, EnergyOrderer, Feedback, RandomOrderer, TRIALS, digest
from benchmarks.engine1.replay import POLICIES, check_permutation, make_policy, run_orderer


def test_required_pairs_preserve_scope_and_missing_values():
    cases = scenarios("queue")
    same = cases["same"].document()["observations"][-1]
    other = cases["other"].document()["observations"][-1]
    assert {key for key in same if same[key] != other[key]} == {"target"}
    assert same["resource_generation"] == other["resource_generation"] == 2
    report = cases["aggregate"].document()["observations"][-1]
    assert report["scope"] == "aggregate"
    assert report["target"] is report["resource_generation"] is None
    assert report["missing_fields"] == ["resource_generation", "target"]
    assert [cases[key].document()["observations"][-1]["state"]
            for key in ("same", "withdrawn", "absent")] == ["healthy", "withdrawn", "absent"]
    assert [row["state"] for row in cases["late_arrival"].document()["observations"]] == ["fault"]


def test_checked_ids_survive_wire_field_order_and_bind_an_operand():
    _, compiled = compile_candidate(("HEALTHY", "SCOPED", "TARGET"))
    _, different = compile_candidate(("HEALTHY", "SCOPED", "GENERATION"))
    document = candidate_document(compiled)
    reverse = json.dumps(document, sort_keys=True)
    reversed_fields = json.loads(reverse, object_pairs_hook=lambda pairs: dict(reversed(pairs)))
    assert digest(document) == digest(reversed_fields)
    assert digest(document) != digest(candidate_document(different))


def test_real_watchdog_admission_evaluation_and_receipt_replay():
    cases = scenarios("queue")
    _, compiled = compile_candidate(("HEALTHY", "SCOPED", "TARGET", "GENERATION", "IN_TIME", "ORIGIN"))
    assert examine(compiled, cases["same"].document(), replay=True).decision == OBSERVE
    for variant in ("other", "aggregate", "withdrawn", "absent", "late_arrival", "old_generation"):
        assert examine(compiled, cases[variant].document(), replay=True).decision == PAUSE


def test_split_moves_complete_lineages_only():
    dev = {case.lineage for case in load_split("dev")}
    heldout = {case.lineage for case in load_split("heldout")}
    assert not dev & heldout
    assert len(dev) == 2
    assert len(heldout) == 6


def test_policy_bootstrap_feedback_and_seed():
    checkpoint = scenarios("queue")["same"].document()
    artifacts, features = catalog()
    remaining = tuple(artifacts)
    budget = Budget(TRIALS, CPU_NS)
    static = EnergyOrderer(features, adaptive=False)
    adaptive = EnergyOrderer(features, adaptive=True)
    base = static.order(checkpoint, remaining, (), budget)
    assert adaptive.order(checkpoint, remaining, (), budget) == base
    selected, *rest = base
    next_budget = replace(budget, trials=budget.trials - 1)
    rank = adaptive.order(checkpoint, tuple(rest), (Feedback(selected, False),), next_budget)
    assert rank != tuple(rest)
    assert adaptive.diagnostics["family_offsets"] == {features[selected].family: 3}
    ordered = RandomOrderer(43).order(checkpoint, remaining, (), budget)
    assert ordered == RandomOrderer(43).order(checkpoint, tuple(reversed(remaining)), (), budget)
    check_permutation(ordered, remaining)
    with pytest.raises(ValueError, match="exact permutation"):
        check_permutation((ordered[0],) * len(ordered), remaining)


def test_model_replay_gets_exact_slate_and_records_first_divergence():
    class AlternateSelector:
        metadata = {"fixture_only": True}

        def select(self, checkpoint, order, features):
            self.slates.append(list(order))
            return {"selected": order[-1], "calls": 1, "input_tokens": 10,
                    "output_tokens": 2, "inference_wall_ns": 0}

    artifacts, features = catalog()
    case = load_split("dev")[0]
    references = [run_orderer(case, artifacts, make_policy(name, 29, features), name, 29) for name in POLICIES]
    consumer = AlternateSelector()
    consumer.slates = []
    result = model_replay(consumer, [case], references, artifacts, features)
    run = result["runs"][0]
    assert run["first_divergence"] == 1
    assert consumer.slates == [row["ordering"] for item in result["runs"] for row in item["trials"]]
    by_policy = {reference["policy"]: reference["trials"] for reference in references}
    for item in result["runs"]:
        assert item["trials"]
        for row, reference in zip(item["trials"], by_policy[item["policy"]]):
            assert row["ordering"] == reference["ordering"]
    assert result["input_tokens"] == 10 * result["calls"]
