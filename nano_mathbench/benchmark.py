"""Enumerate three-bit S-boxes and benchmark bounded reversible-circuit search."""

import argparse
from collections import Counter
import hashlib
import importlib
from itertools import permutations, product
import json
import math
from pathlib import Path
import sys
import time

from . import checker
from .contract import (
    BUDGETS, CONVENTIONS, EXPECTED_DDT, FIXTURES, IDENTITY, MAX_GATES,
    SEEDS, TARGETS, candidate_id, canonical_bytes, digest, trace_name,
)
from .policies import run_policy, fixed_cost, uniform


def peak_working_set():
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessMemory(ctypes.Structure):
            _fields_ = [("size", wintypes.DWORD), ("page_faults", wintypes.DWORD)] + [
                (name, ctypes.c_size_t) for name in
                ("peak_rss", "rss", "peak_paged", "paged", "peak_nonpaged",
                 "nonpaged", "pagefile", "peak_pagefile")
            ]

        get_process = ctypes.WinDLL("kernel32").GetCurrentProcess
        get_process.restype = wintypes.HANDLE
        get_memory = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
        get_memory.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemory), wintypes.DWORD]
        get_memory.restype = wintypes.BOOL
        counts = ProcessMemory()
        counts.size = ctypes.sizeof(counts)
        if not get_memory(get_process(), ctypes.byref(counts), counts.size):
            raise ctypes.WinError(ctypes.get_last_error())
        return counts.peak_rss

    import resource

    rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return rss if sys.platform == "darwin" else rss * 1024


# Reuse the four unordered pairs in each nonzero difference row. Each pair
# contributes twice because both ordered inputs appear in the specified DDT.
DIFFERENCE_PAIRS = [
    [(x, x ^ a) for x in range(8) if x < x ^ a] for a in range(1, 8)
]
SIGN = [tuple(1 - 2 * ((mask & x).bit_count() % 2) for x in range(8))
        for mask in range(1, 8)]


def metrics(table):
    worst_ddt = 0
    for pairs in DIFFERENCE_PAIRS:
        row = [0] * 8
        for x, other in pairs:
            row[table[x] ^ table[other]] += 2
        worst_ddt = max(worst_ddt, max(row))

    worst_walsh = 0
    for signs in SIGN:
        values = [signs[y] for y in table]
        for stride in (1, 2, 4):
            for left in range(0, 8, stride * 2):
                for i in range(left, left + stride):
                    a, b = values[i], values[i + stride]
                    values[i], values[i + stride] = a + b, a - b
        worst_walsh = max(worst_walsh, max(abs(x) for x in values[1:]))
    return worst_ddt, worst_walsh


def enumerate_sboxes(path):
    start_cpu, start_wall = time.process_time(), time.perf_counter()
    stream_hash = hashlib.sha256()
    ddt, walsh, joint = Counter(), Counter(), Counter()
    visited = 0
    previous = ()
    with path.open("wb") as stream:
        for table in permutations(IDENTITY):
            if table <= previous:
                raise RuntimeError("S-box order is not strictly increasing")
            previous = table
            differential, linear = metrics(table)
            row = bytes((*table, differential, linear))
            stream.write(row)
            stream_hash.update(row)
            visited += 1
            ddt[differential] += 1
            walsh[linear] += 1
            joint[f"{differential},{linear}"] += 1
    if visited != math.factorial(8) or ddt != EXPECTED_DDT:
        raise RuntimeError("unexpected differential histogram or domain size")
    observations = {
        "cpu_seconds": time.process_time() - start_cpu,
        "wall_seconds": time.perf_counter() - start_wall,
        "process_peak_working_set_bytes": peak_working_set(),
    }
    return {
        "visited": visited, "unique": visited, "ddt": dict(ddt), "walsh": dict(walsh),
        "joint": dict(joint), "digest": "sha256:" + stream_hash.hexdigest(),
    }, observations


GATES = (
    ("X", 0), ("X", 1), ("X", 2),
    ("CX", 0, 1), ("CX", 0, 2), ("CX", 1, 0), ("CX", 1, 2), ("CX", 2, 0), ("CX", 2, 1),
    ("CCX", 1, 2, 0), ("CCX", 0, 2, 1), ("CCX", 0, 1, 2),
)


def transition(gate):
    controls = sum(1 << i for i in gate[1:-1])
    target = 1 << gate[-1]
    return bytes(x ^ target if x & controls == controls else x for x in range(8))


# bytes.translate requires a 256-entry map; indices 8..255 are unreachable.
TRANSLATIONS = tuple(transition(gate).ljust(256, b"\0") for gate in GATES)


def depth(gates):
    available = [0] * 3
    for _, *wires in gates:
        layer = 1 + max(available[i] for i in wires)
        for i in wires:
            available[i] = layer
    return max(available)


def unpruned_summary(layer_counts):
    summary = []
    for cost in range(4):
        exact = set()
        for gates in product(TRANSLATIONS, repeat=cost):
            table = bytes(IDENTITY)
            for gate in gates:
                table = table.translate(gate)
            exact.add(table)
        summary.append({"cost": cost, "sequences": len(GATES) ** cost,
                        "exact_length_distinct": len(exact), "new_tables": layer_counts[cost]})
    return summary


def build_catalog(path):
    seen = set()
    frontier = {bytes(IDENTITY): ()}
    layer_results = []
    catalog = {}
    solutions = {}
    stream_hash = hashlib.sha256()
    proposals = 1
    targets = {bytes(table): name for name, table in TARGETS.items()}
    with path.open("wb") as stream:
        for cost in range(MAX_GATES + 1):
            layer_results.append({
                "cost": cost, "new_tables": len(frontier), "proposals": proposals,
                "duplicates": proposals - len(frontier),
                "layer_digest": digest([list(table) for table in sorted(frontier)]),
            })
            seen.update(frontier)
            next_layer = {}
            for table, prefix in frontier.items():
                gates = tuple(GATES[i] for i in prefix)
                key = candidate_id(gates)
                entry = {"id": key, "gates": [list(gate) for gate in gates], "depth": depth(gates)}
                catalog[key] = entry
                line = canonical_bytes(entry) + b"\n"
                stream.write(line)
                stream_hash.update(line)
                if table in targets:
                    checked = checker.check_circuit(gates, table)
                    solutions[targets[table]] = {**entry, "table": list(checked), "cost": cost}
                if cost == MAX_GATES:
                    continue
                for i, gate in enumerate(TRANSLATIONS):
                    reached = table.translate(gate)
                    if reached not in seen and reached not in next_layer:
                        next_layer[reached] = (*prefix, i)
            proposals = len(frontier) * len(GATES)
            frontier = next_layer
    hard = TARGETS["nonaffine"]
    witness = next([a, b] for a, b in product(range(1, 8), repeat=2)
                   if hard[0] ^ hard[a] ^ hard[b] ^ hard[a ^ b])
    summary = {
        "digest": "sha256:" + stream_hash.hexdigest(), "size": len(catalog),
        "layers": layer_results, "solutions": solutions, "nonaffine_witness": witness,
        "unpruned_cross_check": unpruned_summary([layer["new_tables"] for layer in layer_results]),
    }
    return catalog, summary


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output_dir", type=Path)
    parser.add_argument("--timeout", type=float, help="Cooperative wall limit per policy, in seconds")
    parser.add_argument("--orderer", action="append", default=[], metavar="MODULE:CALLABLE",
                        help="Add a trusted local policy through the versioned orderer interface")
    args = parser.parse_args()
    if args.timeout is not None and (not math.isfinite(args.timeout) or args.timeout < 0):
        parser.error("--timeout must be finite and nonnegative")
    orderers = [("fixed_cost", fixed_cost)] + [(f"uniform_{seed}", uniform(seed)) for seed in SEEDS]
    for spec in args.orderer:
        module, separator, name = spec.partition(":")
        if not separator or not module or not name:
            parser.error("--orderer expects MODULE:CALLABLE")
        orderers.append((spec, getattr(importlib.import_module(module), name)))
    if len({name for name, _ in orderers}) != len(orderers):
        parser.error("orderer names must be unique")
    output = args.output_dir
    output.mkdir(parents=True, exist_ok=True)
    sboxes, enumeration_observation = enumerate_sboxes(output / "sboxes.bin")
    proof_cpu, proof_wall = time.process_time(), time.perf_counter()
    catalog, proof = build_catalog(output / "catalog.jsonl")
    proof_observation = {
        "cpu_seconds": time.process_time() - proof_cpu,
        "wall_seconds": time.perf_counter() - proof_wall,
    }
    policies = {}
    policy_observations = {}
    trace_dir = output / "trials"
    trace_dir.mkdir(exist_ok=True)
    runs = [("identity", "identity", (1,), fixed_cost)]
    runs.extend((name, "nonaffine", BUDGETS, orderer) for name, orderer in orderers)
    for name, target, budgets, orderer in runs:
        policies[name], policy_observations[name], trace = run_policy(
            catalog, target, budgets, orderer, args.timeout
        )
        (trace_dir / trace_name(name)).write_bytes(trace)
    result = {
        "conventions": CONVENTIONS, "sboxes": sboxes, "catalog": proof,
        "fixtures": {name: {"table": list(table), "metrics": list(metrics(table))}
                     for name, table in FIXTURES.items()},
        "policies": policies, "corruption_controls": checker.corruption_controls(),
    }
    # JSON object keys are strings on the wire, including histogram bins.
    result = json.loads(json.dumps(result))
    receipt = {
        "schema": "nano.mathbench.receipt.v1", "backend": {"kind": "cpu"},
        "result": result, "result_digest": digest(result),
        "observations": {
            "python": sys.version.split()[0], "platform": sys.platform,
            "enumeration": enumeration_observation, "catalog_proof": proof_observation,
            "policies": policy_observations, "timeout_seconds_per_policy": args.timeout,
        },
    }
    (output / "receipt.json").write_bytes(canonical_bytes(receipt) + b"\n")
    print(json.dumps({
        "receipt": str(output / "receipt.json"), "result_digest": receipt["result_digest"],
        "sboxes_digest": sboxes["digest"], "catalog_digest": proof["digest"],
    }, sort_keys=True))


if __name__ == "__main__":
    main()
