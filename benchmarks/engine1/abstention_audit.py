"""Replay the six #119 arms and isolate the latest R1 update on its own history."""
import csv
import gzip
import json
import sys
from collections import Counter, defaultdict
from hashlib import sha256
from pathlib import Path
from statistics import mean

from .executor import catalog
from .matched_baseline import HERE, sha_file
from .matched_policy import matched_policy
from .policy import Budget, Feedback, rank_energy

PIN = "46f871eab6ea0724d61cf2d990bb80b2b4eaa229"
TRACE = "09b5d09ea11c414e6449f30e32621c85958bb77e18e5244d93827011c60c17a9"


def audit(output):
    archive = HERE / "matched/trial-trace.jsonl.gz"
    raw = gzip.decompress(archive.read_bytes())
    assert sha256(raw).hexdigest() == TRACE
    sources = json.loads((HERE / "matched/preregistration.json").read_text())["source_sha256"]
    assert all(sha_file(HERE / name) == value for name, value in sources.items())
    _, features = catalog()
    groups = defaultdict(list)
    observed = {}
    counts = defaultdict(Counter)
    scores = defaultdict(list)
    for line in raw.splitlines():
        row = json.loads(line)
        key = row["case"], row["seed"], row["arm"]
        groups[key].append(row)
        if row["within_scored_window"]:
            verdict = row["status"] == "verified"
            assert observed.setdefault((*key[:2], row["selected"]), verdict) == verdict
    scored = 0
    for (case, seed, arm), rows in groups.items():
        policy = matched_policy(arm, seed, features)
        history = []
        first = 5
        for row in rows:
            t = row["trial"]
            budget = Budget(**row["remaining_budget"])
            order = policy.order(rows[0]["checkpoint"], tuple(row["ordering"]), history, budget)
            assert list(order) == row["ordering"] and order[0] == row["selected"]
            assert row["within_scored_window"] == (first == 5)
            scored += row["within_scored_window"]
            verified = row["status"] == "verified"
            if verified:
                first = min(first, t)
            if arm == "R1" and row["within_scored_window"]:
                label = "verified" if verified else ("public_match" if row["result"]["public_match"] else "public_mismatch")
                stat = counts[label]
                stat["scored_trials"] += 1
                if t < 4 and not verified:
                    stat["eligible_updates"] += 1
                    following = rows[t]
                    raw_energy = following["energy"]["raw_energy"]
                    before, _ = rank_energy(features, raw_energy, history, Budget(**following["remaining_budget"]), explore=True)
                    after = following["ordering"]
                    stat["related_promoted"] += any(features[k].family == features[order[0]].family and after.index(k) < before.index(k) for k in after)
                    if before[0] != after[0]:
                        stat["changed_choices"] += 1
                        other = observed.get((case, seed, before[0]))
                        actual = following["status"] == "verified"
                        outcome = "unknown" if other is None else "helpful" if actual and not other else "harmful" if other and not actual else "tied"
                        stat[outcome] += 1
                        base = groups[case, seed, "R0"][t]
                        stat["displaced_paired_R0_solve"] += (base["within_scored_window"] and base["selected"] == before[0] and base["status"] == "verified")
            if row["status"] == "completed":
                history.append(Feedback(order[0], row["result"]["public_match"]))
        scores[arm].append(first)
    summary = {arm: {"pairs": len(ns), "solves": [sum(n <= t for n in ns) for t in range(1, 5)], "capped_mean": mean(ns)} for arm, ns in scores.items()}
    output.mkdir(parents=True, exist_ok=True)
    receipt = dict(source_pin=PIN, source_sha256=sources, trace_sha256=TRACE, archive_sha256=sha_file(archive),
                   rows=len(raw.splitlines()), scored_rows=scored, reference_rows=len(raw.splitlines())-scored, arms=summary,
                   replay="python -m benchmarks.engine1.abstention_audit OUTPUT",
                   audit_scope="R1 latest update against identical previous history, remaining IDs and exploration. Outcomes compare immediate verification only using scored executions in the same case/seed. Unknown when the alternative was unobserved.")
    (output / "baseline-replay.json").write_text(json.dumps(receipt, indent=2)+"\n")
    fields = "scored_trials eligible_updates changed_choices related_promoted helpful harmful tied unknown displaced_paired_R0_solve".split()
    with (output / "feedback-audit.csv").open("w", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(["feedback_type", *fields])
        for label, stat in sorted(counts.items()):
            writer.writerow([label, *(stat[k] for k in fields)])


if __name__ == "__main__":
    audit(Path(sys.argv[1]))

