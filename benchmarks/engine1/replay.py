"""Replay the frozen deterministic comparison and opt-in exact-slate model replay."""
from __future__ import annotations

import argparse
import json
import platform
from dataclasses import asdict
from pathlib import Path
from statistics import fmean
from time import get_clock_info, perf_counter_ns, process_time_ns

from nano.watchdog import canonical_json

from .executor import candidate_document, catalog, try_candidate
from .fixtures import load_split, split_digest
from .model import MODEL_CONFIG
from .policy import (CPU_NS, EXPLORE_EVERY, MINIMUM_GAIN, SEEDS, TRIALS, UPDATE,
                     Budget, EnergyOrderer, Feedback, Orderer, RandomOrderer, digest)

POLICIES = ("uniform", "static", "adaptive")
CONFIG = {"trials": TRIALS, "cpu_ns": CPU_NS, "seeds": list(SEEDS),
          "minimum_gain_capped_trials": MINIMUM_GAIN, "energy_direction": "minimize",
          "tie_breaking": ["adjusted_energy", "estimated_guard_cost", "candidate_id"],
          "explore_every": EXPLORE_EVERY, "family_update_energy_units": UPDATE}


def check_permutation(order, remaining):
    if len(order) != len(remaining) or set(order) != set(remaining):
        raise ValueError("orderer must return an exact permutation of remaining candidate IDs")


def attempt(case, entry, checkpoint):
    return try_candidate(entry, checkpoint, case.expected,
                         ((record.document(), expected) for record, expected in case.checks))


def make_policy(name, seed, features):
    if name == "uniform":
        return RandomOrderer(seed)
    return EnergyOrderer(features, adaptive=name == "adaptive")


def run_orderer(case, artifacts, policy: Orderer, name, seed):
    remaining, history, rows = tuple(sorted(artifacts)), [], []
    start_cpu, start_wall = process_time_ns(), perf_counter_ns()
    checkpoint = case.checkpoint.document()
    first = None
    first_cpu = first_wall = first_policy_cpu = first_policy_wall = None
    terminal = "budget_exhausted"
    for trial in range(1, TRIALS + 1):
        cpu, policy_wall = process_time_ns(), perf_counter_ns()
        available_cpu = CPU_NS - (cpu - start_cpu)
        if available_cpu <= 0:
            terminal = "cpu_timeout"
            break
        slate = policy.order(checkpoint, remaining, tuple(history), Budget(TRIALS - trial + 1, available_cpu))
        check_permutation(slate, remaining)
        policy_cpu_ns = process_time_ns() - cpu
        row = {"trial": trial, "ordering": list(slate), "selected": None,
               "remaining_budget": {"trials": TRIALS - trial + 1, "cpu_ns": available_cpu},
               "policy_cpu_ns": policy_cpu_ns, "policy_wall_ns": perf_counter_ns() - policy_wall,
               "energy": getattr(policy, "diagnostics", None)}
        rows.append(row)
        if process_time_ns() - start_cpu >= CPU_NS:
            row["status"] = terminal = "cpu_timeout"
            break
        selected = slate[0]
        row["selected"] = selected
        trial_cpu, trial_wall = process_time_ns(), perf_counter_ns()
        result = attempt(case, artifacts[selected], checkpoint)
        row.update(result=result, execution_cpu_ns=process_time_ns() - trial_cpu,
                   execution_wall_ns=perf_counter_ns() - trial_wall)
        if process_time_ns() - start_cpu >= CPU_NS:
            row["status"] = terminal = "cpu_timeout"
            break
        row["status"] = "verified" if result["verified"] else "completed"
        if result["verified"] and first is None:
            first = trial
            first_cpu, first_wall = process_time_ns() - start_cpu, perf_counter_ns() - start_wall
            first_policy_cpu = sum(item["policy_cpu_ns"] for item in rows)
            first_policy_wall = sum(item["policy_wall_ns"] for item in rows)
        if not result["verified"]:
            history.append(Feedback(selected, result["public_match"]))
        remaining = tuple(key for key in remaining if key != selected)
    return {"case": case.name, "lineage": case.lineage, "checkpoint": checkpoint, "policy": name,
            "seed": seed, "trials": rows, "first_verified": first,
            "terminal": "verified" if first is not None else terminal, "slate_terminal": terminal,
            "cpu_ns": first_cpu if first_cpu is not None else process_time_ns() - start_cpu,
            "wall_ns": first_wall if first_wall is not None else perf_counter_ns() - start_wall,
            "policy_cpu_ns": (first_policy_cpu if first_policy_cpu is not None else
                              sum(row["policy_cpu_ns"] for row in rows)),
            "policy_wall_ns": (first_policy_wall if first_policy_wall is not None else
                               sum(row["policy_wall_ns"] for row in rows))}


def rank_changes(run, winners, features):
    changes = []
    for previous, current in zip(run["trials"], run["trials"][1:]):
        if previous["status"] != "completed":
            continue
        energy = current["energy"]
        moved_family = features[previous["selected"]].family
        update = -UPDATE if previous["result"]["public_match"] else UPDATE
        adjusted = energy["adjusted_energy"]
        before = sorted(adjusted, key=lambda key: (adjusted[key] - (update if features[key].family == moved_family else 0),
                                                   features[key].estimated_cost, key))
        after = sorted(adjusted, key=lambda key: (adjusted[key], features[key].estimated_cost, key))
        for candidate in sorted(set(after) & winners):
            old, new = before.index(candidate) + 1, after.index(candidate) + 1
            if old != new:
                changes.append({"after_trial": previous["trial"], "feedback_candidate": previous["selected"],
                                "public_match": previous["result"]["public_match"], "family": moved_family,
                                "update": update, "winner": candidate, "rank_before": old, "rank_after": new})
    return changes


def summarize(runs):
    table = {}
    for name in POLICIES:
        rows = [run for run in runs if run["policy"] == name]
        denominator = len(rows)
        if not denominator:
            continue
        table[name] = {"rows": denominator,
                       "verified_by_trial": [sum(run["first_verified"] is not None and
                                                 run["first_verified"] <= budget for run in rows)
                                             for budget in range(1, TRIALS + 1)],
                       "misses": sum(run["first_verified"] is None for run in rows),
                       "cpu_timeouts": sum(run["terminal"] == "cpu_timeout" for run in rows),
                       "capped_mean_trials": fmean(run["first_verified"] or TRIALS + 1 for run in rows),
                       "total_cpu_ns": sum(run["cpu_ns"] for run in rows),
                       "total_wall_ns": sum(run["wall_ns"] for run in rows),
                       "policy_cpu_ns": sum(run["policy_cpu_ns"] for run in rows),
                       "policy_wall_ns": sum(run["policy_wall_ns"] for run in rows)}
    return table


def compare(summary):
    adaptive = summary["adaptive"]
    gains = {name: summary[name]["capped_mean_trials"] - adaptive["capped_mean_trials"]
             for name in ("static", "uniform")}
    supported = all(gains[name] >= MINIMUM_GAIN
                    and adaptive["verified_by_trial"][-1] >= summary[name]["verified_by_trial"][-1]
                    for name in gains)
    return {"capped_trial_gains": gains, "adoption_supported": supported}


def evaluate(split, model=None):
    artifacts, features = catalog()
    cases = load_split(split)
    entries = {key: {"candidate": candidate_document(artifact), "features": asdict(features[key]),
                     "source": source} for key, (source, artifact) in sorted(artifacts.items())}
    for entry in entries.values():
        entry["features"]["guards"] = list(entry["features"]["guards"])
    runs = [run_orderer(case, artifacts, make_policy(name, seed, features), name, seed)
            for case in cases for seed in SEEDS for name in POLICIES]
    winners = {case.name: {key for key, entry in artifacts.items()
                           if attempt(case, entry, case.checkpoint.document())["verified"]}
               for case in cases}
    for run in runs:
        if run["policy"] == "adaptive":
            run["winner_rank_changes"] = rank_changes(run, winners[run["case"]], features)
    summary = summarize(runs)
    model_result = {"status": "unavailable", "reason": "no approved pinned model allocation supplied",
                    "configuration": {**MODEL_CONFIG, "model_tree_sha256": None},
                    "calls": 0, "input_tokens": 0, "output_tokens": 0, "inference_wall_ns": 0}
    if model is not None:
        from .model import model_replay
        model_result = model_replay(model, cases, runs, artifacts, features)
    return {"schema": "nano.engine1.report/v1", "split": split, "configuration": CONFIG,
            "python": platform.python_version(), "platform": platform.system(),
            "process_cpu_clock_resolution_ns": round(get_clock_info("process_time").resolution * 1e9),
            "catalog_digest": digest({"catalog": entries}),
            "split_digest": split_digest(split, cases), "catalog": entries,
            "deterministic": {"summary": summary, "comparison": compare(summary), "runs": runs},
            "model": model_result}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "heldout"), required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--model-allocation", type=Path, help="Existing approved local Model 1 allocation")
    args = parser.parse_args()
    if args.model_allocation is None:
        report = evaluate(args.split)
    else:
        from .model import open_model
        with open_model(args.model_allocation) as model:
            report = evaluate(args.split, model)
    args.output.write_text(canonical_json(report) + "\n", encoding="ascii")
    print(json.dumps({key: report[key] for key in ("split", "catalog_digest", "split_digest")}, sort_keys=True))
    print(json.dumps(report["deterministic"]["summary"], sort_keys=True))
    print(json.dumps(report["deterministic"]["comparison"], sort_keys=True))
    print("Model arm:", report["model"]["status"])


if __name__ == "__main__":
    main()
