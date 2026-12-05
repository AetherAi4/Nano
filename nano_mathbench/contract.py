"""Public inputs and byte contracts shared by the producer and checker."""

import hashlib
import json

IDENTITY = tuple(range(8))
TARGETS = {
    "identity": IDENTITY,
    # Order 0..7 by SHA-256 of the ASCII string nano-engine2-circuit-v1:<x>.
    "nonaffine": (1, 0, 7, 6, 2, 3, 5, 4),
}
FIXTURES = {"identity": IDENTITY, "nonlinear": (0, 1, 2, 4, 3, 6, 7, 5)}
MAX_GATES = 8
SEEDS = (17, 29, 43, 61, 97)
BUDGETS = (128, 1024, 4096, 8192, 16384, 40320)
BATCH_SIZE = 512
EXPECTED_DDT = {2: 10752, 4: 18816, 8: 10752}
CONVENTIONS = {
    "input_order": "integers 0 through 7, wire i has weight 2**i",
    "cost": "one per gate",
    "depth": "earliest layer respecting prior gates on every shared wire",
    "ancillas": 0,
    "gates": "X(target), CX(control,target), CCX(control,control,target)",
    "max_gates": MAX_GATES,
    "ddt": "maximum count across a=1..7 and b=0..7, over all eight inputs",
    "walsh": "max over u,v=1..7 of |sum_x (-1)^(u dot x xor v dot S(x))|",
    "walsh_units": "raw amplitude; maximum absolute correlation is amplitude / 8",
    "sbox_stream": "10 bytes per row: eight outputs, DDT maximum, Walsh amplitude",
}


def canonical_bytes(value):
    # Same compact sorted UTF-8 encoding as nano_qsearch for this JSON domain.
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False
    ).encode("utf-8")


def digest(value):
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def candidate_id(gates):
    return digest({"schema": "nano.mathbench.candidate.v1", "gates": gates})


def seeded_uniform(values, seed):
    """Fisher–Yates with SHA-256 counter draws and rejection of modulo bias."""
    ordered = list(values)
    counter = 0
    for upper in range(len(ordered), 1, -1):
        limit = (1 << 256) - (1 << 256) % upper
        while True:
            wire = f"nano.mathbench.uniform.v1:{seed}:{counter}".encode("ascii")
            draw = int.from_bytes(hashlib.sha256(wire).digest(), "big")
            counter += 1
            if draw < limit:
                break
        other = draw % upper
        ordered[upper - 1], ordered[other] = ordered[other], ordered[upper - 1]
    return ordered


def trace_name(policy):
    return digest({"policy": policy}).removeprefix("sha256:") + ".bin"
