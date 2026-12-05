"""Ordering interface and trial accounting for the frozen circuit catalog."""

from collections import Counter
import hashlib
import time
from types import MappingProxyType

from .checker import circuit
from .contract import BATCH_SIZE, MAX_GATES, TARGETS, seeded_uniform


def fixed_cost(checkpoint, remaining_ids, prior_feedback, remaining_budget):
    return remaining_ids


def uniform(seed):
    def order(checkpoint, remaining_ids, prior_feedback, remaining_budget):
        if not prior_feedback:
            ranked[:] = seeded_uniform(remaining_ids, seed)
        live = set(remaining_ids)
        return [key for key in ranked if key in live]

    ranked = []
    return order


def run_policy(catalog, target_name, budgets, orderer, timeout=None):
    """Return deterministic accounting, timing observations, and packed trial ordinals."""
    start = time.perf_counter()
    start_cpu = time.process_time()
    deadline = None if timeout is None else start + timeout
    ordinals = {key: index for index, key in enumerate(catalog)}
    metadata = MappingProxyType({
        key: (len(entry["gates"]), entry["depth"], tuple(entry["gates"][0])
              if entry["gates"] else ())
        for key, entry in catalog.items()
    })
    target = TARGETS[target_name]
    remaining = dict.fromkeys(catalog)
    costs = Counter(info[0] for info in metadata.values())
    first_match = None
    first_match_wall = None
    proof_trial = None
    proof_wall = None
    incumbent = None
    feedback = []
    snapshots = []
    snapshot_times = []
    trace = bytearray()
    trace_hash = hashlib.sha256()
    timed_out = False

    def snapshot(budget):
        left = next((i for i in range(MAX_GATES + 1) if costs[i]), None)
        cheaper_left = left
        if incumbent is not None and (left is None or left >= incumbent["cost"]):
            cheaper_left = None
        return {
            "budget": budget, "trials": len(feedback), "checker_calls": len(feedback),
            "duplicate_trials": 0, "incumbent": incumbent,
            "exhausted": not remaining, "lowest_unexhausted_cost_layer": left,
            "lowest_unresolved_cost_layer": cheaper_left,
            "proven_minimum_gate_count": incumbent is not None and cheaper_left is None,
            "trace_digest": "sha256:" + trace_hash.hexdigest(),
        }

    for budget in budgets:
        while len(feedback) < budget and remaining:
            if deadline is not None and time.perf_counter() >= deadline:
                timed_out = True
                break
            checkpoint = {
                "schema": "nano.mathbench.order-checkpoint.v1",
                "target_name": target_name, "target": target,
                "candidate_metadata": metadata, "trials_spent": len(feedback),
            }
            ranked = tuple(orderer(checkpoint, tuple(remaining), tuple(feedback),
                                   budgets[-1] - len(feedback)))
            if len(ranked) != len(remaining) or set(ranked) != remaining.keys():
                raise ValueError("orderer must return every remaining candidate ID exactly once")
            for key in ranked[:min(BATCH_SIZE, budget - len(feedback))]:
                if deadline is not None and time.perf_counter() >= deadline:
                    timed_out = True
                    break
                entry = catalog[key]
                cost = len(entry["gates"])
                table = circuit(entry["gates"])
                equal_outputs = sum(left == right for left, right in zip(table, target))
                matched = equal_outputs == 8
                feedback.append((key, equal_outputs, matched))
                del remaining[key]
                costs[cost] -= 1
                encoded = ordinals[key].to_bytes(2, "big")
                trace.extend(encoded)
                trace_hash.update(encoded)
                if matched:
                    first_match = len(feedback)
                    first_match_wall = time.perf_counter() - start
                    incumbent = {**entry, "table": list(table), "cost": cost}
                if incumbent is not None and proof_trial is None:
                    if not any(costs[i] for i in range(incumbent["cost"])):
                        proof_trial = len(feedback)
                        proof_wall = time.perf_counter() - start
            if timed_out:
                break
        snapshots.append(snapshot(budget))
        snapshot_times.append(time.perf_counter() - start)
        if timed_out:
            break

    return {
        "target": target_name, "requested_budgets": list(budgets),
        "status": "TIMEOUT" if timed_out else "COMPLETED",
        "trials_to_first_match": first_match,
        "trials_to_optimality_proof": proof_trial,
        "budgets": snapshots,
    }, {
        "cpu_seconds": time.process_time() - start_cpu,
        "wall_seconds": time.perf_counter() - start,
        "wall_seconds_to_first_match": first_match_wall,
        "wall_seconds_to_optimality_proof": proof_wall,
        "wall_seconds_at_budgets": snapshot_times,
    }, trace
