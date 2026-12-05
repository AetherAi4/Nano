"""Independent verifier. Imports the public contract, never the producer."""

import argparse
from collections import Counter
import hashlib
from itertools import product
import json
from math import factorial
from pathlib import Path

from .contract import (
    BUDGETS, CONVENTIONS, EXPECTED_DDT, FIXTURES, IDENTITY, MAX_GATES, SEEDS, TARGETS,
    candidate_id, canonical_bytes, digest, seeded_uniform, trace_name,
)


class CheckError(ValueError):
    """An input or receipt failed an independent check."""


def require(condition, reason):
    if not condition:
        raise CheckError(reason)


def permutation(table):
    require(
        len(table) == 8 and all(type(x) is int for x in table)
        and set(table) == set(range(8)),
        "NON_PERMUTATION",
    )
    return tuple(table)


def metrics(table):
    table = permutation(table)
    differences = Counter(
        (x ^ y, table[x] ^ table[y]) for x in range(8) for y in range(8) if x != y
    )
    # Dot products as three explicit bit coordinates, independent of the
    # producer's precomputed signs and fast Walsh transform.
    mask_values = [
        tuple(sum(((mask >> i) & 1) * ((value >> i) & 1) for i in range(3)) % 2
              for value in range(8))
        for mask in range(1, 8)
    ]
    components = [tuple(mask[value] for value in table) for mask in mask_values]
    walsh = max(
        abs(8 - 2 * sum(a != b for a, b in zip(left, right)))
        for left in mask_values for right in components
    )
    return max(differences.values()), walsh


def check_metrics(table, claims):
    require(metrics(table) == tuple(claims), "METRIC_MISMATCH")


def circuit(gates, *, reversed_wires=False):
    """Evaluate a circuit on all inputs as little-endian Boolean wire arrays."""
    require(len(gates) <= MAX_GATES, "GATE_BOUND")
    checked = []
    for gate in gates:
        require(isinstance(gate, (list, tuple)) and bool(gate), "INVALID_GATE")
        op, *wires = gate
        count = {"X": 1, "CX": 2, "CCX": 3}.get(op) if isinstance(op, str) else None
        require(
            count == len(wires) and all(type(i) is int and 0 <= i < 3 for i in wires)
            and len(set(wires)) == len(wires),
            "INVALID_GATE",
        )
        require(op != "CCX" or wires[0] < wires[1], "NONCANONICAL_CONTROLS")
        checked.append(tuple(2 - i if reversed_wires else i for i in wires))
    table = []
    for value in range(8):
        bits = [bool(value & (1 << i)) for i in range(3)]
        for *controls, target in checked:
            if all(bits[i] for i in controls):
                bits[target] = not bits[target]
        table.append(sum(bit << i for i, bit in enumerate(bits)))
    return tuple(table)


def check_circuit(gates, target, *, reversed_wires=False):
    expected = permutation(target)
    actual = circuit(gates, reversed_wires=reversed_wires)
    require(actual == expected, "TRUTH_TABLE_MISMATCH")
    return actual


def depth(gates):
    # Find the longest path through the circuit's shared-wire precedence DAG.
    levels = []
    for index, gate in enumerate(gates):
        wires = set(gate[1:])
        levels.append(1 + max(
            (levels[j] for j in range(index) if wires.intersection(gates[j][1:])),
            default=0,
        ))
    return max(levels, default=0)


def unrank(index):
    pool = list(range(8))
    result = []
    for slots in range(7, -1, -1):
        choice, index = divmod(index, factorial(slots))
        result.append(pool.pop(choice))
    return tuple(result)


def verify_sboxes(path):
    raw_hash = hashlib.sha256()
    ddt, walsh, joint = Counter(), Counter(), Counter()
    with path.open("rb") as stream:
        for rank in range(factorial(8)):
            row = stream.read(10)
            table = unrank(rank)
            require(tuple(row[:8]) == table, f"SBOX_ORDER_OR_COVERAGE:{rank}")
            check_metrics(table, row[8:])
            raw_hash.update(row)
            ddt[row[8]] += 1
            walsh[row[9]] += 1
            joint[f"{row[8]},{row[9]}"] += 1
        require(not stream.read(1), "SBOX_EXTRA_ROWS")
    require(ddt == EXPECTED_DDT, "DDT_HISTOGRAM_MISMATCH")
    return {
        "visited": factorial(8), "unique": factorial(8),
        "ddt": dict(sorted(ddt.items())), "walsh": dict(sorted(walsh.items())),
        "joint": dict(sorted(joint.items())), "digest": "sha256:" + raw_hash.hexdigest(),
    }


def gate_library():
    gates = [("X", i) for i in range(3)]
    gates.extend(("CX", c, t) for c in range(3) for t in range(3) if c != t)
    gates.extend(("CCX", *[i for i in range(3) if i != t], t) for t in range(3))
    return tuple(gates)


def independently_reachable(library):
    # Store sets of reachable tables, with no searcher gate evaluation,
    # representative circuits, prefix ordering, or candidate-ID logic.
    generators = [circuit((gate,)) for gate in library]
    frontier = {IDENTITY}
    seen = set()
    for _ in range(MAX_GATES + 1):
        yield frontier
        seen.update(frontier)
        frontier = {
            tuple(gate[x] for x in table) for table in frontier for gate in generators
        } - seen


def unpruned_check(library, layers, bound=3):
    reachable = set()
    counts = []
    for cost in range(bound + 1):
        exact = {circuit(gates) for gates in product(library, repeat=cost)}
        require(exact - reachable == layers[cost], f"UNPRUNED_MISMATCH:{cost}")
        reachable.update(exact)
        counts.append({"cost": cost, "sequences": len(library) ** cost,
                       "exact_length_distinct": len(exact),
                       "new_tables": len(layers[cost])})
    return counts


def verify_catalog(path):
    library = gate_library()
    order = {gate: i for i, gate in enumerate(library)}
    layers = list(independently_reachable(library))
    cost_of = {table: cost for cost, layer in enumerate(layers) for table in layer}
    seen = set()
    running_hash = hashlib.sha256()
    previous_key = None
    solutions = {}
    solution_ordinals = {}
    candidate_costs = []
    with path.open("rb") as stream:
        for line in stream:
            entry = json.loads(line)
            gates = tuple(tuple(gate) for gate in entry["gates"])
            table = circuit(gates)
            require(line == canonical_bytes(entry) + b"\n", "CATALOG_NONCANONICAL")
            require(entry == {
                "id": candidate_id(gates), "gates": [list(gate) for gate in gates],
                "depth": depth(gates),
            }, "CATALOG_CANDIDATE_MISMATCH")
            key = (len(gates), tuple(order[gate] for gate in gates))
            require(previous_key is None or previous_key < key, "CATALOG_ORDER")
            previous_key = key
            require(table not in seen and cost_of.get(table) == len(gates), "CATALOG_COVERAGE")
            seen.add(table)
            running_hash.update(line)
            for name, target in TARGETS.items():
                if table == target:
                    solutions[name] = {**entry, "table": list(table), "cost": len(gates)}
                    solution_ordinals[name] = len(candidate_costs)
            candidate_costs.append(len(gates))
    require(seen == cost_of.keys(), "CATALOG_MISSING_TABLES")
    # An affine table must have zero second differences. Find a witness.
    target = TARGETS["nonaffine"]
    witness = next(
        ([a, b] for a, b in product(range(1, 8), repeat=2)
         if target[0] ^ target[a] ^ target[b] ^ target[a ^ b]),
        None,
    )
    require(witness is not None, "AFFINE_HARD_TARGET")
    results = []
    for cost, layer in enumerate(layers):
        proposals = 1 if cost == 0 else len(library) * len(layers[cost - 1])
        results.append({
            "cost": cost, "new_tables": len(layer), "proposals": proposals,
            "duplicates": proposals - len(layer), "layer_digest": digest(sorted(layer)),
        })
    report = {
        "digest": "sha256:" + running_hash.hexdigest(), "size": len(seen),
        "layers": results, "solutions": solutions,
        "nonaffine_witness": witness, "unpruned_cross_check": unpruned_check(library, layers),
    }
    return report, candidate_costs, solution_ordinals


def verify_policies(root, policies, catalog, costs, solutions):
    required = {"identity", "fixed_cost", *(f"uniform_{seed}" for seed in SEEDS)}
    require(required <= policies.keys(), "POLICY_MISSING_BASELINE")
    canonical_order = list(range(len(costs)))
    uniforms = {f"uniform_{seed}": seeded_uniform(canonical_order, seed) for seed in SEEDS}
    for name, claimed in policies.items():
        target = "identity" if name == "identity" else "nonaffine"
        budgets = (1,) if target == "identity" else BUDGETS
        data = (root / "trials" / trace_name(name)).read_bytes()
        require(len(data) % 2 == 0, f"TRACE_RECORD_SIZE:{name}")
        order = [int.from_bytes(data[i:i + 2], "big") for i in range(0, len(data), 2)]
        require(len(set(order)) == len(order) and all(i < len(costs) for i in order),
                f"TRACE_INVALID_ORDINALS:{name}")
        if name in ("identity", "fixed_cost"):
            require(order == canonical_order[:len(order)], f"TRACE_FIXED_ORDER:{name}")
        if name in uniforms:
            require(order == uniforms[name][:len(order)], f"TRACE_UNIFORM_ORDER:{name}")
        require(len(order) <= budgets[-1], f"TRACE_BUDGET:{name}")
        complete = len(order) == min(budgets[-1], len(costs))
        status = "COMPLETED" if complete else "TIMEOUT"
        solution = catalog["solutions"].get(target)
        positions = {ordinal: trial for trial, ordinal in enumerate(order, start=1)}
        first_match = positions.get(solutions.get(target))
        proof_trial = None
        if first_match is not None:
            cheaper = [i for i, cost in enumerate(costs) if cost < solution["cost"]]
            if all(i in positions for i in cheaper):
                proof_trial = max(first_match, max((positions[i] for i in cheaper), default=0))

        snapshots = []
        remaining = Counter(costs)
        previous_trials = 0
        for budget in budgets:
            trials = min(budget, len(order))
            remaining.subtract(costs[i] for i in order[previous_trials:trials])
            previous_trials = trials
            left = next((i for i in range(MAX_GATES + 1) if remaining[i]), None)
            incumbent = solution if first_match is not None and first_match <= trials else None
            proven = proof_trial is not None and proof_trial <= trials
            snapshots.append({
                "budget": budget, "trials": trials, "checker_calls": trials,
                "duplicate_trials": 0, "incumbent": incumbent,
                "exhausted": trials == len(costs), "lowest_unexhausted_cost_layer": left,
                "lowest_unresolved_cost_layer": None if proven else left,
                "proven_minimum_gate_count": proven,
                "trace_digest": "sha256:" + hashlib.sha256(data[:trials * 2]).hexdigest(),
            })
            if not complete and trials < budget:
                break
        require(claimed == {
            "target": target, "requested_budgets": list(budgets), "status": status,
            "trials_to_first_match": first_match, "trials_to_optimality_proof": proof_trial,
            "budgets": snapshots,
        }, f"POLICY_ACCOUNTING:{name}")


def corruption_controls():
    asymmetric = (("X", 0), ("CCX", 0, 1, 2))
    table = (1, 0, 7, 2, 5, 4, 3, 6)
    check_circuit(asymmetric, table)
    check_metrics(FIXTURES["identity"], (8, 8))
    nonlinear = FIXTURES["nonlinear"]
    nonlinear_claims = metrics(nonlinear)
    attacks = (
        ("reversed_wires", "TRUTH_TABLE_MISMATCH",
         lambda: check_circuit(asymmetric, table, reversed_wires=True)),
        ("corrupted_circuit", "TRUTH_TABLE_MISMATCH",
         lambda: check_circuit(asymmetric[:-1], table)),
        ("non_permutation", "NON_PERMUTATION", lambda: metrics((0,) * 8)),
        ("altered_metric", "METRIC_MISMATCH",
         lambda: check_metrics(nonlinear, (nonlinear_claims[0], nonlinear_claims[1] + 2))),
    )
    receipts = []
    for name, expected, operation in attacks:
        try:
            operation()
        except CheckError as error:
            require(str(error) == expected, f"WRONG_REFUSAL:{name}")
            receipts.append({"control": name, "status": "REFUSED", "reason": str(error)})
        else:
            raise CheckError(f"CORRUPTION_ACCEPTED:{name}")
    return receipts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path, help="Directory produced by the benchmark")
    args = parser.parse_args()
    root = args.output_dir
    receipt = json.loads((root / "receipt.json").read_bytes())
    require(receipt["schema"] == "nano.mathbench.receipt.v1", "RECEIPT_SCHEMA")
    require(digest(receipt["result"]) == receipt["result_digest"], "RECEIPT_DIGEST")
    sboxes = verify_sboxes(root / "sboxes.bin")
    catalog, costs, solutions = verify_catalog(root / "catalog.jsonl")
    verify_policies(root, receipt["result"]["policies"], catalog, costs, solutions)
    fixtures = {name: {"table": list(table), "metrics": list(metrics(table))}
                for name, table in FIXTURES.items()}
    expected = {
        "sboxes": json.loads(canonical_bytes(sboxes)), "catalog": catalog,
        "fixtures": fixtures, "conventions": CONVENTIONS,
        "corruption_controls": corruption_controls(),
    }
    for field, value in expected.items():
        require(receipt["result"][field] == value, f"RECEIPT_FIELD:{field}")
    print(json.dumps({
        "status": "VERIFIED", "result_digest": receipt["result_digest"],
        "sboxes_digest": sboxes["digest"], "catalog_digest": catalog["digest"],
        "corruption_controls": expected["corruption_controls"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
