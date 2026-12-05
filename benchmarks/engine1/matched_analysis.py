"""Paired summaries and lineage-cluster intervals for the frozen experiment."""
from collections import defaultdict
from random import Random
from statistics import fmean

from .policy import TRIALS

MISS = TRIALS + 1
BOOTSTRAPS = 20_000
BOOTSTRAP_SEED = 731121
CONTRASTS = (("R1", "R0"), ("R1", "H0"), ("R1", "H1"),
             ("R1", "R1_NEUTRAL"), ("R1_NEUTRAL", "R0"), ("H1", "H1_NEUTRAL"))


def summarize_arms(rows, arms):
    summary = {}
    for arm in arms:
        runs = [row for row in rows if row["policy"] == arm]
        first = [row["first_verified"] for row in runs]
        summary[arm] = {
            "rows": len(runs),
            "solves": [sum(n is not None and n <= trial for n in first) for trial in range(1, MISS)],
            "misses": first.count(None),
            "timeouts": sum(row["terminal"] == "cpu_timeout" for row in runs),
            "capped_mean": fmean(n or MISS for n in first),
            "cpu_ns": sum(row["cpu_ns"] for row in runs),
            "wall_ns": sum(row["wall_ns"] for row in runs),
        }
    return summary


def paired_interval(pairs, treatment, control):
    by_lineage = defaultdict(list)
    for pair in pairs:
        active, base = (pair[arm]["first_verified"] for arm in (treatment, control))
        by_lineage[pair[treatment]["lineage"]].append(
            ((base or MISS) - (active or MISS), int(active is not None) - int(base is not None)))
    totals = [(sum(x for x, _ in group), sum(y for _, y in group), len(group))
              for _, group in sorted(by_lineage.items())]
    numerator, solve_numerator, count = map(sum, zip(*totals))
    rng = Random(BOOTSTRAP_SEED)
    attempts, solves = [], []
    for _ in range(BOOTSTRAPS):
        a, s, n = map(sum, zip(*rng.choices(totals, k=len(totals))))
        attempts.append(a / n)
        solves.append(s / n)
    low, high = BOOTSTRAPS // 40, 39 * BOOTSTRAPS // 40 - 1
    attempts.sort()
    solves.sort()
    return {"gain": numerator / count, "gain_ci95": [attempts[low], attempts[high]],
            "solve_rate_delta": solve_numerator / count, "solve_delta_ci95": [solves[low], solves[high]]}


def compare_pairs(pairs, summaries):
    results = {f"{treatment}/{control}": paired_interval(pairs, treatment, control)
               for treatment, control in CONTRASTS}
    primary = results["R1/R0"]
    feedback = results["R1/R1_NEUTRAL"]
    positive = feedback["gain_ci95"][0] > 0
    no_regression = all(
        summaries["R1"]["solves"][-1] >= summaries[arm]["solves"][-1]
        for arm in ("R0", "H0", "H1", "R1_NEUTRAL")
    )
    no_slowdown = all(results[f"R1/{arm}"]["gain"] >= 0 for arm in ("H0", "H1"))
    if primary["gain"] >= 0.50 and primary["gain_ci95"][0] > 0 and positive and no_regression and no_slowdown:
        verdict = "adopt for the tested consumer"
    elif primary["gain_ci95"][1] < 0.50 or feedback["gain_ci95"][1] <= 0 or not no_regression or not no_slowdown:
        verdict = "keep opt-in"
    else:
        verdict = "inconclusive"
    return {"contrasts": results, "positive_feedback": positive, "no_four_trial_solve_regression": no_regression,
            "no_slowdown_vs_heuristic_arms": no_slowdown, "verdict": verdict}
