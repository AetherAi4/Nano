"""Freeze or score the single abstention challenger. Output directory must be new."""
import argparse
import csv
import json
import platform
import re
from dataclasses import asdict
from pathlib import Path
from time import perf_counter_ns, process_time_ns

from .abstention_audit import PIN
from .abstention_cases import cohort
from .abstention_policy import TrialOrder
from .executor import candidate_document, catalog
from .fixtures import split_digest
from .matched_analysis import MISS, paired_interval
from .matched_baseline import HERE, sha_file
from .policy import Budget, CPU_NS, TRIALS, digest
from .replay import attempt

ARMS = ("R0", "R1", "N", "A")
SEEDS = (1009, 1013, 1019, 1021, 1031, 1033, 1039, 1049)
FROZEN = HERE / "abstention/preregistration.json"


def manifest():
    cases = cohort()
    artifacts, features = catalog()
    entries = {k: dict(candidate=candidate_document(a), source=s, features=asdict(features[k]))
               for k, (s, a) in artifacts.items()}
    for entry in entries.values():
        entry["features"]["guards"] = list(entry["features"]["guards"])
    catalog_id = digest({"catalog": entries})
    assert catalog_id == "sha256:2dc69c275adbbefc9bafd4f7ad6931d5df346c48beef3e00968abe7756559ce9"
    return dict(pre_score_commit=None, parent=PIN, runtime="3.13.5", arms=ARMS, seeds=SEEDS,
                cases=len(cases), pairs=len(cases)*len(SEEDS), lineages=len({c.lineage for c in cases}),
                cohort_digest=split_digest("abstention/v1", cases),
                lineage_digest=digest({"mapping":[(c.name,c.lineage) for c in cases]}),
                case_author="Codex", answers_retained_by="Codex evaluator module, same author, source-inspectable. Only completed public feedback enters the policy.",
                lineage_scope="Eight focal interactions. Shared verifier and synthetic projection limit generalization.",
                catalog_digest=catalog_id, verifier=sha_file(HERE/"executor.py"),
                sources={name:sha_file(HERE/name) for name in ("abstention_policy.py","abstention_cases.py","abstention_replay.py","matched_analysis.py","policy.py","replay.py")},
                trials=TRIALS, cpu_ns=CPU_NS, miss_penalty=MISS, timing="Process time includes initialization, ranking and verification. Timeout if elapsed >= cap, even for a returned solve.",
                rule="On the latest completed unverified public match, discard that update permanently and use neutral order on current remaining IDs for this step, including trial-four exploration. On mismatch apply all retained mismatches.",
                primary="R0 minus A mean capped attempts", practical_target=0.5,
                adoption="Gain >= 0.50, lower 95% bound > 0, four-trial solve-rate lower 95% bound >= 0 against R0, and lower gain bound > 0 against N.",
                repair="A versus R1 lower gain bound > 0 and four-trial solve rate point change >= 0. Otherwise unestablished.",
                uncertainty="Paired whole-lineage percentile bootstrap, 20000 draws, seed 731121. Zero-based indices 500 and 19499. All siblings and seeds retained together.",
                model="No model inference in this experiment.")


def run(case, seed, arm, artifacts, features):
    start, wall = process_time_ns(), perf_counter_ns()
    policy = TrialOrder(arm, features, seed)
    remaining = list(sorted(artifacts))
    checkpoint = case.checkpoint.document()
    latest = first = None
    rows = []
    timeout = False
    for trial in range(1, TRIALS+1):
        begin, tick = process_time_ns(), perf_counter_ns()
        available = CPU_NS - (begin-start)
        record = dict(case=case.name, lineage=case.lineage, seed=seed, arm=arm, trial=trial,
                      public_feedback=latest, public_feedback_ref=None, decision=None, reason="TIMEOUT_BEFORE_POLICY",
                      pre_order_digest=None, post_order_digest=None, exploration=None, selected_id=None, verifier_receipt=None)
        if available > 0:
            order, decision = policy.choose(remaining, latest, Budget(TRIALS-trial+1, available))
            record.update(decision)
            if process_time_ns()-start < CPU_NS:
                key = order[0]
                result = attempt(case, artifacts[key], checkpoint)
                record["verifier_receipt"] = result
                latest = dict(candidate_id=key, public_match=result["public_match"], receipt_digest=result["receipt_digest"])
                remaining.remove(key)
        elapsed = process_time_ns()-start
        timeout = elapsed >= CPU_NS
        verified = not timeout and record["verifier_receipt"]["verified"]
        record.update(cpu_ns=process_time_ns()-begin, wall_ns=perf_counter_ns()-tick,
                      cumulative_cpu_ns=elapsed, cumulative_wall_ns=perf_counter_ns()-wall, timeout=timeout)
        rows.append(record)
        if verified or timeout:
            first = trial if verified else None
            break
    return dict(lineage=case.lineage, first_verified=first, timeout=timeout, rows=rows,
                abstentions=sum(r["reason"]=="MATCH_UNVERIFIED" for r in rows))


def score(output, pin):
    frozen = json.loads(FROZEN.read_text())
    assert re.fullmatch("[a-f0-9]{40}", pin)
    assert frozen == json.loads(json.dumps(manifest())) and platform.python_version()==frozen["runtime"]
    output.mkdir(parents=True, exist_ok=False)
    (output/"preregistration.json").write_text(json.dumps(dict(frozen,pre_score_commit=pin),indent=2)+"\n")
    artifacts, features = catalog()
    pairs = []
    with (output/"trial-trace.jsonl").open("w", newline="\n") as trace, (output/"paired-results.csv").open("w",newline="") as csvfile:
        writer = csv.writer(csvfile)
        fields = ("first_solve","capped_attempts","abstentions","timeouts")
        writer.writerow(["case","lineage","seed",*(f"{arm}_{f}" for arm in ARMS for f in fields)])
        for case in cohort():
            for seed in SEEDS:
                pair = {a:run(case,seed,a,artifacts,features) for a in ARMS}
                assert len({p["rows"][0]["selected_id"] for p in pair.values()})==1
                pairs.append(pair)
                values = [case.name,case.lineage,seed]
                for p in pair.values():
                    first = p["first_verified"]
                    values.extend((first or "miss", first or MISS, p["abstentions"], int(p["timeout"])))
                    for row in p["rows"]:
                        trace.write(json.dumps(row,separators=(",",":"))+"\n")
                writer.writerow(values)
    for arm in ARMS:
        first = [p[arm]["first_verified"] or MISS for p in pairs]
        print(arm, [sum(v<=t for v in first) for t in range(1,5)], sum(first)/len(first))
        if arm!="A":
            print("A versus",arm,paired_interval(pairs,"A",arm))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("command",choices=("freeze","score"))
    p.add_argument("output",type=Path)
    p.add_argument("--pre-score-commit")
    args = p.parse_args()
    if args.command=="freeze":
        args.output.write_text(json.dumps(manifest(),indent=2)+"\n")
    else:
        score(args.output,args.pre_score_commit)

