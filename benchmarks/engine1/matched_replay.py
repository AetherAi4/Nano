"""Freeze or replay the matched-start Engine 1 experiment."""
import argparse
import csv
import json
import platform
import re
from collections import Counter
from dataclasses import asdict
from pathlib import Path
from time import get_clock_info

from nano.watchdog import evaluate_watchdog

from .executor import candidate_document, catalog, frame_of
from .fixtures import load_split, split_digest
from .matched_analysis import BOOTSTRAPS, BOOTSTRAP_SEED, MISS, compare_pairs, summarize_arms
from .matched_baseline import BASE, HERE, baseline_report, read_archived, sha_file
from .matched_fixtures import SPLIT, load_matched_cases
from .matched_policy import ARMS, CONTROLS, matched_policy
from .model import MODEL_CONFIG
from .policy import CPU_NS, EXPLORE_EVERY, TRIALS, UPDATE, digest
from .replay import run_orderer

SEEDS = (101, 211, 307, 419, 523, 631, 743, 857)
TEST = "python -m pytest -q tests/test_engine1_matched.py tests/test_engine1_ordering.py tests/test_watchdog.py"


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def preregistration():
    cases = load_matched_cases()
    development = {split: load_split(split) for split in ("dev", "heldout")}
    assert not ({case.lineage for case in cases} &
                {case.lineage for group in development.values() for case in group})
    return {
        "schema": "nano.engine1.matched-preregistration/v1",
        "pre_score_commit": None,
        "baseline_merge": BASE, "runtime": "CPython 3.13.5",
        "catalog_digest": read_archived()["catalog_digest"],
        "verifier_sha256": sha_file(HERE / "executor.py"),
        "source_sha256": {name: sha_file(HERE / name) for name in
                          ("executor.py", "fixtures.py", "policy.py", "replay.py", "model.py",
                           "matched_policy.py", "matched_fixtures.py", "matched_replay.py",
                           "matched_analysis.py", "matched_baseline.py")},
        "case_author": "Codex (this experiment)",
        "answers_retained_by": "Codex evaluator fixture module, outside the orderer inputs. "
                               "Same author as implementation; source-inspectable and no independent blind custody.",
        "family_split": {
            "new_split": SPLIT, "new_split_digest": split_digest(SPLIT, cases),
            "development_digests": {split: split_digest(split, group) for split, group in development.items()},
            "development_lineages": sorted({case.lineage for group in development.values() for case in group}),
            "holdout_case_ids": [case.name for case in cases],
            "holdout_lineage_case_counts": dict(sorted(Counter(case.lineage for case in cases).items())),
            "basis": "Fresh sequence-based focal families over the same defensive projection and contracts. "
                     "No #118 case reused; cluster related receiver, origin and source families together.",
        },
        "seeds": list(SEEDS), "trials": TRIALS, "process_cpu_ns": CPU_NS, "miss_penalty": MISS,
        "sample_size": {"pairs": len(cases) * len(SEEDS), "cases": len(cases),
                        "lineages": len({case.lineage for case in cases}), "seeds_per_case": len(SEEDS)},
        "ranker": {"initial_random_position_units": 1, "first_position": 0,
                   "family_update_on_public_match": -UPDATE, "family_update_on_public_mismatch": UPDATE,
                   "explore_every": EXPLORE_EVERY, "exploration": "best remaining adjusted rank in "
                                                                  "lower half of remaining initial rank",
                   "tie_break": ["adjusted energy", "estimated guard cost", "canonical candidate ID"],
                   "exploration_rng": None, "tie_break_rng": None},
        "primary_contrast": "mean paired R0 capped attempts minus R1 capped attempts (positive favors R1)",
        "secondary_contrasts": ["R1/H0", "R1/H1", "R1/R1_NEUTRAL", "R1_NEUTRAL/R0", "H1/H1_NEUTRAL"],
        "acceptance_threshold": {
            "adopt": "R1/R0 point gain >= 0.50 and its lower 95% bound > 0; "
                     "R1/R1_NEUTRAL lower 95% bound > 0; four-trial solves >= every comparison arm "
                     "(R0, H0, H1, R1_NEUTRAL); and point capped-attempt gains >= 0 versus H0 and H1.",
            "positive_feedback": "R1/R1_NEUTRAL lower 95% gain bound > 0 on this consumer.",
            "keep_opt_in": "Primary upper bound < 0.50, feedback-only upper bound <= 0, "
                           "four-trial solve regression, or slower than either heuristic arm.",
            "inconclusive": "Otherwise; retain opt-in default. Report solve-rate intervals separately.",
        },
        "uncertainty": {
            "method": "paired lineage-cluster percentile bootstrap; resample entire lineages with "
                      "replacement and recompute the mean across all sampled case/seed pairs",
            "draws": BOOTSTRAPS, "seed": BOOTSTRAP_SEED, "interval": 0.95,
            "endpoints": "sorted draw indices 499 and 19499 (zero-based)",
            "missing": "timeouts and unverified arms count as misses with capped value five",
        },
        "timing": "Reuse #118 process_time_ns accounting including reranking. Report wall separately. "
                  "Only time and outcomes through first verified solve count; reference slates may continue.",
        "model": "Optional exact deterministic slate replay via the pinned bridge after deterministic "
                 "scoring, with approved allocation, calls, tokens and actual IDs. No model feedback reordering.",
    }


def neutral_check(pairs):
    control = {}
    for static, adaptive, neutral in (("R0", "R1", "R1_NEUTRAL"), ("H0", "H1", "H1_NEUTRAL")):
        result = {"matched_initial_slates": 0, "matched_first_choices": 0,
                  "neutral_checked_slates_before_exploration": 0, "neutral_trial_four_comparable": 0,
                  "neutral_trial_four_selection_changes": 0}
        for pair in pairs:
            first, updated, blank = (pair[arm]["trials"] for arm in (static, adaptive, neutral))
            assert first[0]["ordering"] == updated[0]["ordering"] == blank[0]["ordering"]
            assert first[0]["selected"] == updated[0]["selected"] == blank[0]["selected"]
            assert first[0]["selected"] is not None
            result["matched_initial_slates"] += 1
            result["matched_first_choices"] += 1
            for row, reference in zip(blank, first):
                assert not row["energy"]["family_offsets"]
                if row["trial"] < EXPLORE_EVERY:
                    assert row["ordering"] == reference["ordering"] and row["energy"]["explored"] is None
                    result["neutral_checked_slates_before_exploration"] += 1
                elif row["selected"] is not None and reference["selected"] is not None:
                    result["neutral_trial_four_comparable"] += 1
                    result["neutral_trial_four_selection_changes"] += row["selected"] != reference["selected"]
        control[neutral] = result
    return control


def trace_rows(run, features):
    trials = run["trials"]
    feedback = []
    for index, trial in enumerate(trials):
        result = trial.get("result")
        update = None
        if trial["status"] == "completed":
            update = {"candidate_id": trial["selected"], "public_match": result["public_match"]}
        received = list(feedback) if run["policy"] in ("R1", "H1") else []
        yield {"case": run["case"], "lineage": run["lineage"], "seed": run["seed"],
               "arm": run["policy"], **trial, "feedback_used_to_rank": received,
               "permitted_feedback_from_trial": update,
               "selected_template_family": features[trial["selected"]].family if trial["selected"] else None,
               "within_scored_window": run["first_verified"] is None or trial["trial"] <= run["first_verified"],
               "checkpoint": run["checkpoint"] if index == 0 else None,
               "initial_order": trials[0]["ordering"] if index == 0 else None,
               "resulting_order": trials[index + 1]["ordering"] if index + 1 < len(trials) else None}
        if update is not None:
            feedback.append(update)


def write_pairs(path, pairs):
    with path.open("w", encoding="utf-8", newline="") as file:
        writer = csv.writer(file, lineterminator="\n")
        fields = ("outcome", "first_verified", "capped_attempts", "cpu_ns", "wall_ns", "timeout")
        writer.writerow(("case", "seed", "lineage", *(f"{arm}_{field}" for arm in (*ARMS, *CONTROLS)
                                                      for field in fields)))
        for pair in pairs:
            run = pair["R0"]
            record = [run["case"], run["seed"], run["lineage"]]
            for arm in (*ARMS, *CONTROLS):
                row = pair[arm]
                first = row["first_verified"]
                record.extend((row["terminal"], first, first or MISS, row["cpu_ns"], row["wall_ns"],
                               int(row["terminal"] == "cpu_timeout")))
            writer.writerow(record)


def first_divergence(pairs, *, helpful):
    examples = []
    for pair in pairs:
        base, treatment = pair["R0"], pair["R1"]
        gain = (base["first_verified"] or MISS) - (treatment["first_verified"] or MISS)
        if (gain > 0 if helpful else gain < 0):
            for a, b in zip(base["trials"], treatment["trials"]):
                if a["selected"] != b["selected"]:
                    examples.append((b["trial"], -abs(gain), treatment["case"], treatment["seed"], gain, a, b,
                                     treatment["trials"][:b["trial"] - 1], pair["R1_NEUTRAL"]["trials"]))
                    break
    return min(examples, key=lambda row: row[:4]) if examples else None


def decision_text(pairs, summary, analysis, model, features, commit):
    primary = analysis["contrasts"]["R1/R0"]
    low, high = primary["gain_ci95"]
    lines = ["# Nano Engine 1 matched feedback", "", f"**Verdict — {analysis['verdict']}.**", "",
             f"R1 saved **{primary['gain']:+.3f} capped attempts** per pair versus R0 "
             f"(95% lineage-cluster interval {low:+.3f} to {high:+.3f}; target +0.50). "
             f"The exploration-matched result {'supports' if analysis['positive_feedback'] else 'does not establish'} "
             "a positive feedback effect. The recommendation applies to the deterministic consumer at this budget.",
             "", "| Arm | Solves at 1 / 2 / 3 / 4 | Misses | CPU timeouts | Mean capped attempts | CPU s | Wall s |",
             "| --- | ---: | ---: | ---: | ---: | ---: | ---: |"]
    for arm, item in summary.items():
        solves = " / ".join(map(str, item["solves"]))
        lines.append(f"| {arm} | {solves} | {item['misses']} | {item['timeouts']} | {item['capped_mean']:.3f} "
                     f"| {item['cpu_ns']/1e9:.3f} | {item['wall_ns']/1e9:.3f} |")
    lines += ["", "| Paired contrast | Attempts saved | 95% interval | 4-trial solve change (pp) | 95% interval (pp) |",
              "| --- | ---: | ---: | ---: | ---: |"]
    for contrast, item in analysis["contrasts"].items():
        a, b = item["gain_ci95"]
        s, t = item["solve_delta_ci95"]
        lines.append(f"| {contrast} | {item['gain']:+.3f} | {a:+.3f} to {b:+.3f} | "
                     f"{item['solve_rate_delta']*100:+.1f} | {s*100:+.1f} to {t*100:+.1f} |")
    lines += ["", "Intervals resample all siblings and seeds within each lineage together. "
              "Fixture author and evaluator were the same, and all timelines are synthetic.", ""]
    for label, helpful in (("Helpful", True), ("Harmful", False)):
        example = first_divergence(pairs, helpful=helpful)
        if example is None:
            lines += [f"- **{label} pair.** No example with different capped attempts and a selected-ID divergence."]
            continue
        trial, _, case, seed, gain, a, b, prior, blank = example
        offsets = b["energy"]["family_offsets"]
        prior_match = ", ".join(f"{features[row['selected']].family}={row['result']['public_match']}"
                                for row in prior if row["status"] == "completed")
        neutral = next((row["selected"] for row in blank if row["trial"] == trial), None)
        lines += [f"- **{label} pair.** `{case}`, seed {seed}. First different choice was trial {trial}. "
                  f"R0 chose `{a['selected']}`, R1 chose `{b['selected']}`, and neutral R1 chose `{neutral}`. "
                  f"The preceding public matches were {prior_match}. R1's family offsets were `{offsets}`. "
                  f"Exploration {'was active' if b['energy']['explored'] else 'was inactive'} at that trial. "
                  f"R1 saved {gain:+d} capped attempts."]
    lines += ["", f"**Model.** {model['status']}. Calls {model['calls']}, input tokens {model['input_tokens']}, "
              f"output tokens {model['output_tokens']}. {model.get('reason', '')}", "",
              f"**Pre-score commit.** `{commit}`.", "", "**Tests**", "", f"```sh\n{TEST}\n```", "",
              "Review and CI references are attached to the experiment pull request.", ""]
    return "\n".join(lines)


def score(args):
    manifest = json.loads(args.manifest.read_text(encoding="utf-8"))
    if not re.fullmatch("[a-f0-9]{40}", args.pre_score_commit):
        raise SystemExit("Expected the exact preregistration commit SHA")
    if (manifest != {**preregistration(), "pre_score_commit": args.pre_score_commit}
            or platform.python_version() != manifest["runtime"].split()[-1]):
        raise SystemExit("Runtime or frozen manifest mismatch")
    baseline = baseline_report(args.refactored_trace, args.original_trace)
    if baseline["mismatch"]:
        raise SystemExit("The pinned baseline and matched heuristic arms must reproduce #118")
    args.output.mkdir(parents=True, exist_ok=True)
    write_json(args.output / "baseline-replay.json", baseline)
    artifacts, features = catalog()
    entries = {key: {"candidate": candidate_document(artifact), "features": asdict(features[key]),
                     "source": source} for key, (source, artifact) in artifacts.items()}
    for entry in entries.values():
        entry["features"]["guards"] = list(entry["features"]["guards"])
    if digest({"catalog": entries}) != manifest["catalog_digest"]:
        raise SystemExit("Checked candidate bytes differ from the frozen catalog")
    cases = load_matched_cases()
    pairs = [{arm: run_orderer(case, artifacts, matched_policy(arm, seed, features), arm, seed)
              for arm in (*ARMS, *CONTROLS)} for case in cases for seed in SEEDS]
    check = neutral_check(pairs)
    runs = [run for pair in pairs for run in pair.values()]
    summary = summarize_arms(runs, (*ARMS, *CONTROLS))
    analysis = compare_pairs(pairs, summary)
    exported_receipts = set()
    with (args.output / "trial-trace.jsonl").open("w", encoding="utf-8", newline="\n") as file:
        for run in runs:
            for row in trace_rows(run, features):
                if result := row.get("result"):
                    receipt_id = result["receipt_digest"]
                    if receipt_id not in exported_receipts:
                        artifact = artifacts[row["selected"]][1]
                        receipt = evaluate_watchdog(artifact, frame_of(run["checkpoint"])).to_dict()
                        if digest(receipt) != receipt_id:
                            raise ValueError("Public receipt export differs from budgeted verification")
                        row["public_verifier_receipt"] = receipt
                        exported_receipts.add(receipt_id)
                file.write(json.dumps(row, separators=(",", ":"), sort_keys=True) + "\n")
    write_pairs(args.output / "paired-results.csv", pairs)
    model = {"status": "unavailable", "reason": "No approved pinned Model 1 allocation was supplied.",
             "configuration": MODEL_CONFIG, "calls": 0, "input_tokens": 0, "output_tokens": 0}
    if args.model_allocation is not None:
        from .model import model_replay, open_model
        with open_model(args.model_allocation) as consumer:
            model = model_replay(consumer, cases, [run for run in runs if run["policy"] in ARMS], artifacts, features,
                                 report=lambda rows: {"summary": summarize_arms(rows, ARMS)})
        write_json(args.output / "model-replay.json", model)
    contract = {"schema": "nano.engine1.matched-policy/v1", "pre_score_commit": args.pre_score_commit,
                "arm_contract": {"R0": "follow seeded permutation", "R1": "permutation plus update/exploration",
                                 "H0": "follow #118 static heuristic", "H1": "#118 adaptive"},
                "score": "start at persistent zero-based permutation position (R) or #118 energy (H); "
                         "sum -3 for public match and +3 for mismatch in the tried template family "
                         "on each completed unverified trial; minimize energy, guard cost, then candidate ID.",
                "rng": {"initialization": "fresh CPython Random(case/seed pairing uses same integer seed) "
                                          "shuffles sorted candidate IDs once per random arm",
                        "exploration": "deterministic #118 trial-four schedule; no random draws",
                        "tie_breaking": "deterministic guard cost and candidate ID; no random draws"},
                "neutral_feedback": {"definition": "suppress all feedback at the ranker with the same "
                                                   "initialization and exploration schedule", "checks": check},
                "trace_receipts": "First occurrence of each public verifier receipt includes its full canonical "
                                  "body, reproduced after scoring and checked against the budgeted receipt digest. "
                                  "Later references share that digest.",
                "reference_clock_resolution_ns": round(get_clock_info("process_time").resolution * 1e9),
                "platform": platform.platform(), "runtime": platform.python_version(), "summary": summary,
                "analysis": analysis, "model": {key: value for key, value in model.items() if key != "runs"}}
    write_json(args.output / "policy-contract.json", contract)
    (args.output / "decision.md").write_text(
        decision_text(pairs, summary, analysis, model, features, args.pre_score_commit),
        encoding="utf-8", newline="\n")
    print(json.dumps({"summary": summary, "analysis": analysis}, indent=2))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    freeze = commands.add_parser("freeze")
    freeze.add_argument("--output", type=Path, required=True)
    freeze.add_argument("--bind-freeze-commit", help="SHA of the original commit freezing this manifest")
    run = commands.add_parser("score")
    run.add_argument("--manifest", type=Path, required=True)
    run.add_argument("--pre-score-commit", required=True)
    run.add_argument("--original-trace", type=Path, required=True)
    run.add_argument("--refactored-trace", type=Path, required=True)
    run.add_argument("--output", type=Path, required=True)
    run.add_argument("--model-allocation", type=Path)
    args = parser.parse_args()
    if args.command == "freeze":
        write_json(args.output, {**preregistration(), "pre_score_commit": args.bind_freeze_commit})
    else:
        score(args)


if __name__ == "__main__":
    main()
