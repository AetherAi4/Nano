"""Paired descriptive metrics and case-lineage bootstrap for Lane 3."""
from __future__ import annotations

import csv
import random
from collections import defaultdict
from statistics import mean

from .diagnostic import ARMS, MAX_MS


BOOTSTRAP_SEED = 31972
DRAWS = 20_000
MIN_USEFUL_CHECKS_SAVED = 0.5
MIN_SOLVE_LIFT = 0.10
MIN_LINEAGES = 64

METRICS = ("correct", "confident_wrong", "avoidable_abstention", "justified_abstention",
           "execution_failure", "checks_used", "elapsed_ms", "browser_ms", "capped_decisive_ms",
           "check_timeouts", "unavailable_checks", "process_timeout")
COSTS = ("checks_used", "elapsed_ms", "browser_ms", "capped_decisive_ms")

def proposal():
    return {
        "lineages": MIN_LINEAGES, "cases_per_arm": 112, "lineages_per_block": 16,
        "draws": DRAWS, "bootstrap_seed": BOOTSTRAP_SEED,
        "minimum_correct_lift": MIN_SOLVE_LIFT,
        "minimum_checks_saved_on_joint_solves": MIN_USEFUL_CHECKS_SAVED,
        "safety": "no new confidently wrong case, no loss of a justified indeterminate abstention, "
                  "no loss of a correct incumbent diagnosis",
    }


def metric(row, name):
    if name == "capped_decisive_ms":
        return row["time_to_decisive_ms"] if row["time_to_decisive_ms"] is not None else MAX_MS
    if name in row:
        return int(row[name])
    return int(row["result"] == name)


def matched(rows):
    blocks = defaultdict(dict)
    for row in rows:
        key = (row["lineage"], row["case"])
        if row["arm"] in blocks[key]:
            raise ValueError(f"repeated first output: {key}")
        blocks[key][row["arm"]] = row
    if not blocks or any(set(block) != set(ARMS) for block in blocks.values()):
        raise ValueError("each case requires all first attempts")
    return blocks


def paired_rows(rows):
    blocks = matched(rows)
    output = []
    for (lineage, case), arms in blocks.items():
        for comparator in ARMS[:-1]:
            a, b = arms["nano"], arms[comparator]
            output.append({
                "lineage": lineage, "case": case, "comparator": comparator,
                "nano_result": a["result"], "baseline_result": b["result"],
                "jointly_solved": int(a["result"] == b["result"] == "correct"),
                **{f"nano_{key}": metric(a, key) for key in METRICS},
                **{f"baseline_{key}": metric(b, key) for key in METRICS},
            })
    return output


def interval(rows, name, jointly_solved=False):
    # Resample lineages represented in the original cohort. For conditional
    # estimates, keep zero-eligible clusters and omit undefined draws.
    groups = defaultdict(list)
    for row in rows:
        group = groups[row["lineage"]]
        if not jointly_solved or row["jointly_solved"]:
            group.append(row[f"nano_{name}"] - row[f"baseline_{name}"])
    buckets = [(sum(values), len(values)) for _, values in sorted(groups.items())]
    count = sum(n for _, n in buckets)
    if not count:
        return None
    point = sum(total for total, _ in buckets) / count
    rng = random.Random(BOOTSTRAP_SEED)
    draws = []
    for _ in range(DRAWS):
        sample = rng.choices(buckets, k=len(buckets))
        n = sum(group_n for _, group_n in sample)
        if n:
            draws.append(sum(total for total, _ in sample) / n)
    draws.sort()
    lower = draws[int(0.025 * (len(draws) - 1))]
    upper = draws[int(0.975 * (len(draws) - 1))]
    return count, point, lower, upper


def report(output, judgments):
    pairs = paired_rows(judgments)
    with (output / "paired-results.csv").open("w", encoding="ascii", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=list(pairs[0]), lineterminator="\n")
        writer.writeheader()
        writer.writerows(pairs)
    lines = [
        "# Lane 3 decision", "",
        "**Keep the incumbent. Blind scoring pending.**", "",
        "Seven disclosed cases exercised four policies. Each result below is a deterministic fixture replay. "
        "Browser and observation durations are simulated charges. The fixture author also built the runner.", "",
        "| Arm | Starts | Correct | Confident wrong | Avoidable abstain | Justified abstain | Execution failure | "
        "Check timeouts | Mean checks | Mean browser seconds | Mean decisive seconds on solves |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for arm in ARMS:
        rows = [row for row in judgments if row["arm"] == arm]
        decisive = [row["time_to_decisive_ms"] for row in rows if row["result"] == "correct"]
        values = [len(rows), *(sum(metric(row, key) for row in rows) for key in METRICS[:5]),
                  sum(row["check_timeouts"] for row in rows),
                  f"{mean(row['checks_used'] for row in rows):.2f}",
                  f"{mean(row['browser_ms'] for row in rows) / 1_000:.2f}",
                  f"{mean(decisive) / 1_000:.2f}" if decisive else "-"]
        lines.append("| " + " | ".join(map(str, [arm, *values])) + " |")
    lines.extend([
        "", "Differences below are Nano minus comparator. A negative cost difference favors Nano. "
        "Intervals resample the four disclosed lineages and are descriptive only.", "",
        "| Comparator | Population | Metric | Paired cases | Mean difference | 95% lineage interval |",
        "| --- | --- | --- | ---: | ---: | ---: |",
    ])
    for comparator in ARMS[:-1]:
        rows = [row for row in pairs if row["comparator"] == comparator]
        for joint in (False, True):
            for key in COSTS if joint else ("correct", *COSTS):
                estimate = interval(rows, key, joint)
                if estimate is not None:
                    n, point, lo, hi = estimate
                    lines.append(f"| {comparator} | {'Jointly solved' if joint else 'All starts'} "
                                 f"| {key} | {n} | {point:+.3f} | [{lo:+.3f}, {hi:+.3f}] |")
    lines.append("")
    for direction, predicate in (
        ("Helped", lambda row: row["nano_correct"] > row["baseline_correct"] or (
            row["jointly_solved"] and row["nano_checks_used"] < row["baseline_checks_used"])),
        ("Hurt", lambda row: row["nano_correct"] < row["baseline_correct"] or (
            row["jointly_solved"] and row["nano_checks_used"] > row["baseline_checks_used"])),
    ):
        example = next((row for row in pairs if predicate(row)), None)
        if example:
            a, b = example["nano_checks_used"], example["baseline_checks_used"]
            lines.append(f"- **{direction}**. {example['case']} against {example['comparator']}. "
                         f"Nano {example['nano_result']} with {a} checks. "
                         f"Comparator {example['baseline_result']} with {b} checks.")
    lines.extend([
        "", "The proposed blind gate requires 64 independently verified lineages, a lower 95% paired "
        "interval bound of at least +0.10 correct diagnoses per start and at least 0.5 checks saved "
        "on jointly solved cases versus each baseline. Any newly wrong confident diagnosis, "
        "loss of a justified indeterminate abstention, or loss of an incumbent correct diagnosis keeps the incumbent. "
        "The custodian must accept the workload, gate and analysis before dispatch.", "",
    ])
    (output / "decision.md").write_text("\n".join(lines), encoding="utf-8", newline="\n")
