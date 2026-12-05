"""Compare the pinned #118 archive with the original replay and matched heuristic arms."""
import gzip
import json
from hashlib import sha256
from pathlib import Path

from .executor import catalog
from .matched_policy import matched_policy
from .policy import Budget, Feedback, digest

BASE = "9e7101d1473e57f45cf2110965cbb82d1c78ceb8"
REPLAY = "python -m benchmarks.engine1.replay --split heldout --output engine1-trace.json"
HERE = Path(__file__).resolve().parent


def sha_file(path):
    return "sha256:" + sha256(path.read_bytes()).hexdigest()


def read_archived():
    return json.loads(gzip.decompress((HERE / "heldout-trace.json.gz").read_bytes()))


def stable_trials(run):
    return {"first_verified": run["first_verified"], "terminal": run["terminal"],
            "slate_terminal": run["slate_terminal"], "trials": [
                {key: row[key] for key in ("trial", "ordering", "selected", "energy", "status", "result")
                 if key in row} for row in run["trials"]]}


def stable_report(report):
    return {"configuration": report["configuration"], "catalog_digest": report["catalog_digest"],
            "split_digest": report["split_digest"], "runs": [
                {"case": run["case"], "lineage": run["lineage"], "seed": run["seed"],
                 "policy": run["policy"], "checkpoint": run["checkpoint"],
                 "winner_rank_changes": run.get("winner_rank_changes"), **stable_trials(run)}
                for run in report["deterministic"]["runs"]]}


def baseline_report(refactored_path, original_path):
    archived = read_archived()
    original = json.loads(original_path.read_text(encoding="ascii"))
    replayed = json.loads(refactored_path.read_text(encoding="ascii"))
    artifacts, features = catalog()
    mismatches = []
    legacy_arms = {"static": "H0", "adaptive": "H1"}
    checked_runs = checked_slates = 0
    for run in archived["deterministic"]["runs"]:
        arm = legacy_arms.get(run["policy"])
        if arm is None:
            continue
        checked_runs += 1
        orderer = matched_policy(arm, run["seed"], features)
        remaining, history = tuple(sorted(artifacts)), []
        for row in run["trials"]:
            checked_slates += 1
            slate = orderer.order(run["checkpoint"], remaining, tuple(history), Budget(**row["remaining_budget"]))
            if list(slate) != row["ordering"] or digest(orderer.diagnostics) != digest(row["energy"]):
                mismatches.append({"case": run["case"], "seed": run["seed"], "arm": arm, "trial": row["trial"]})
                break
            if row["status"] == "completed":
                history.append(Feedback(row["selected"], row["result"]["public_match"]))
            remaining = tuple(key for key in remaining if key != row["selected"])
    stable = {kind: digest(stable_report(report)) for kind, report in
              (("archived", archived), ("original", original), ("refactored", replayed))}
    return {"nano_pr": "https://github.com/AetherAi4/Nano/pull/118", "nano_commit": BASE,
            "original_replay_command": REPLAY,
            "catalog_digest": original["catalog_digest"], "split_digest": original["split_digest"],
            "verifier_source_sha256": sha_file(HERE / "executor.py"),
            "budget": {"trials": 4, "process_cpu_ns": 250_000_000, "miss_penalty": 5},
            "budget_digest": digest({"trials": 4, "process_cpu_ns": 250_000_000, "miss_penalty": 5}),
            "raw_trace_digests": {"archived_gzip": sha_file(HERE / "heldout-trace.json.gz"),
                                  "original": sha_file(original_path),
                                  "refactored": sha_file(refactored_path)},
            "stable_trace_digests": stable,
            "stable_trace_excludes": "CPU and wall timing, including remaining process CPU by trial",
            "original_arm_results": original["deterministic"]["summary"],
            "heuristic_arm_pairs_checked": checked_runs, "heuristic_arm_slates_checked": checked_slates,
            "heuristic_arm_mismatches": mismatches,
            "mismatch": len(set(stable.values())) != 1 or bool(mismatches)}
