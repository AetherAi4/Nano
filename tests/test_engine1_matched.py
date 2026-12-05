"""Controls for the matched-start Engine 1 comparison."""
from benchmarks.engine1.matched_analysis import paired_interval
from benchmarks.engine1.matched_policy import matched_policy
from benchmarks.engine1.policy import Budget, Feedback, Features, family_offsets


def features():
    return {"a": Features("core", (), 0, 2), "b": Features("health", (), 1, 1),
            "c": Features("core", (), 2, 5), "d": Features("health", (), 3, 2),
            "e": Features("identity", (), 4, 2), "f": Features("identity", (), 5, 2)}


def budget(trial):
    return Budget(5 - trial, 250_000_000)


def test_family_updates_accumulate_and_keep_original_scale():
    info = features()
    assert family_offsets(info, (Feedback("a", True),)) == {"core": -3}
    assert family_offsets(info, (Feedback("a", False),)) == {"core": 3}
    assert family_offsets(info, (Feedback("a", True), Feedback("c", True), Feedback("b", False))) == {
        "core": -6, "health": 3}


def test_matched_random_positions_do_not_move_and_updates_can_change_the_next_choice():
    info = features()
    candidates = tuple(info)
    checkpoint = {"observations": [], "target": "a"}
    r0, r1 = (matched_policy(arm, 101, info) for arm in ("R0", "R1"))
    slate = r0.order(checkpoint, candidates, (), budget(1))
    assert r1.order(checkpoint, candidates[::-1], (), budget(1)) == slate
    assert tuple(r1.diagnostics["raw_energy"][key] for key in slate) == tuple(range(len(slate)))
    first = slate[0]
    assert slate[:3] == ("d", "a", "f")
    remaining = tuple(key for key in candidates if key != first)
    history = (Feedback(first, True),)
    assert r0.order(checkpoint, remaining, history, budget(2)) == slate[1:]
    assert r1.order(checkpoint, remaining, history, budget(2))[0] == "b"
    assert r1.diagnostics["adjusted_energy"]["b"] == r1.diagnostics["raw_energy"]["b"] - 3
    assert r1.order(checkpoint, remaining, (Feedback(first, False),), budget(2))[0] == "a"


def test_neutral_comparisons_diverge_only_on_trial_four_exploration():
    info = features()
    checkpoint = {"observations": [], "target": "a"}
    for fixed_arm, adaptive_arm, neutral_arm in (("R0", "R1", "R1_NEUTRAL"), ("H0", "H1", "H1_NEUTRAL")):
        fixed, adaptive, neutral = (matched_policy(arm, 101, info)
                                    for arm in (fixed_arm, adaptive_arm, neutral_arm))
        remaining = tuple(info)
        history = ()
        for trial in range(1, 5):
            static = fixed.order(checkpoint, remaining, history, budget(trial))
            blank = neutral.order(checkpoint, remaining, history, budget(trial))
            assert neutral.diagnostics["family_offsets"] == {}
            if trial == 1:
                assert adaptive.order(checkpoint, remaining, (), budget(trial)) == static
            if trial < 4:
                assert blank == static
                history = (*history, Feedback(blank[0], True))
                remaining = tuple(key for key in remaining if key != blank[0])
            else:
                assert blank[0] == static[len(static) // 2] == neutral.diagnostics["explored"]


def test_bootstrap_keeps_all_rows_with_each_lineage():
    def pair(lineage, matched, base):
        return {"R1": {"lineage": lineage, "first_verified": matched}, "R0": {"first_verified": base}}

    interval = paired_interval([pair("siblings", 1, None), pair("siblings", None, 1),
                                pair("other", 4, None)], "R1", "R0")
    assert interval["gain"] == 1 / 3
    assert interval["gain_ci95"] == [0, 1]
    assert interval["solve_delta_ci95"] == [0, 1]
