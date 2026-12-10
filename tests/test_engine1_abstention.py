import pytest

from benchmarks.engine1.abstention_policy import TrialOrder
from benchmarks.engine1.executor import catalog
from benchmarks.engine1.matched_policy import matched_policy
from benchmarks.engine1.policy import Budget, Feedback


@pytest.mark.parametrize("arm,reference", [("R0","R0"),("R1","R1"),("N","R1_NEUTRAL"),("A","R1_NEUTRAL")])
def test_public_replay_matches_reference(arm, reference):
    _, features = catalog()
    policy = TrialOrder(arm, features, 101)
    ref = matched_policy(reference, 101, features)
    remaining, history, latest = tuple(features), [], None
    for t in range(4):
        budget = Budget(4-t, 250_000_000)
        actual, receipt = policy.choose(remaining, latest, budget)
        expected = ref.order({}, remaining, history, budget)
        assert actual == expected
        if arm == "A":
            assert receipt["pre_order_digest"] == receipt["post_order_digest"]
            assert receipt["public_feedback_ref"] == (str(t) if t else None)
        assert (receipt["exploration"] is not None) == (t == 3 and arm != "R0")
        pick = actual[0]
        remaining = tuple(k for k in remaining if k != pick)
        latest = dict(candidate_id=pick, public_match=True, receipt_digest=str(t+1))
        history.append(Feedback(pick, True))


def test_mixed_history_abstains_on_exploration():
    _, features = catalog()
    a = TrialOrder("A", features, 211)
    n = TrialOrder("N", features, 211)
    remaining = list(features)
    latest = None
    for t, match in enumerate((False, False, True, True)):
        budget = Budget(4-t, 250_000_000)
        slate, record = a.choose(remaining, latest, budget)
        neutral, _ = n.choose(remaining, latest, budget)
        if t == 3:
            assert record["reason"] == "MATCH_UNVERIFIED" and slate == neutral
        elif t:
            assert record["decision"] == "APPLY_UPDATE"
        remaining.remove(slate[0])
        latest = dict(candidate_id=slate[0], public_match=match, receipt_digest="public")
    assert len(remaining) == len(features)-4

