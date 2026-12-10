"""Bounded, host-scored search over typed repair observations."""

from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations
import json
from time import monotonic


GRAMMAR = "repair-evidence/v1"
PREDICATES = (
    "same_subject", "same_target", "same_generation", "same_run_probe",
    "independently_sourced", "verified_status",
)
CLOSURE = "closure_supported"
FAULT = "continuing_fault_supported"
UNKNOWN = "undetermined"
VERDICTS = (CLOSURE, FAULT, UNKNOWN)
SPEC = {
    "id": GRAMMAR,
    "predicates": list(PREDICATES),
    "mandatory_admission": "observation and receiver arrival are at or before cutoff",
    "verdicts": list(VERDICTS),
    "expression": "fold statuses of rows satisfying a conjunction of binding predicates",
    "fold": "one distinct eligible status supports that verdict; zero or conflicting statuses abstain",
    "cost": "fold costs 1; each distinct selected predicate costs 1",
    "cost_order": ["ascending AST cost", "ascending canonical ASCII JSON"],
    "canonicalization": "a conjunction is a sorted set; enumeration visits each subset once",
    "maximum_cost": 1 + len(PREDICATES),
    "counterexample_order": ["ascending row count", "ascending canonical typed input", "ascending case ID"],
}


def canonical(value):
    return json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return "sha256:" + sha256(canonical(value).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Row:
    bindings: tuple[bool, ...]
    status: str

    def __post_init__(self):
        if (type(self.bindings) is not tuple or len(self.bindings) != len(PREDICATES)
                or any(type(value) is not bool for value in self.bindings)
                or self.status not in (CLOSURE, FAULT)):
            raise ValueError("invalid repair evidence row")

    def payload(self):
        return dict(zip(PREDICATES, self.bindings)) | {"status": self.status}


@dataclass(frozen=True)
class Program:
    required: tuple[str, ...]

    def __post_init__(self):
        if (type(self.required) is not tuple or any(name not in PREDICATES for name in self.required)
                or self.required != tuple(sorted(set(self.required)))):
            raise ValueError("invalid canonical repair rule")

    @classmethod
    def parse(cls, value):
        if type(value) is not dict or set(value) != {"all"} or type(value["all"]) is not list:
            raise ValueError("expected a repair rule conjunction")
        names = value["all"]
        if len(names) > len(PREDICATES) or any(name not in PREDICATES for name in names):
            raise ValueError("unknown or excess repair predicates")
        return cls(tuple(sorted(set(names))))

    @property
    def payload(self):
        return {"all": list(self.required)}

    @property
    def cost(self):
        return 1 + len(self.required)

    def statuses(self, rows):
        indices = tuple(PREDICATES.index(name) for name in self.required)
        return {row.status for row in rows if all(row.bindings[index] for index in indices)}

    def evaluate(self, rows):
        statuses = self.statuses(rows)
        return next(iter(statuses)) if len(statuses) == 1 else UNKNOWN


@dataclass(frozen=True)
class Example:
    case_id: str
    rows: tuple[Row, ...]
    expected: str

    def __post_init__(self):
        if (not isinstance(self.case_id, str) or not self.case_id or self.expected not in VERDICTS
                or type(self.rows) is not tuple or any(type(row) is not Row for row in self.rows)):
            raise ValueError("invalid registered oracle example")

    @property
    def inputs(self):
        return sorted((row.payload() for row in self.rows), key=canonical)


def _enumerate():
    programs = (Program(subset) for size in range(len(PREDICATES) + 1)
                for subset in combinations(sorted(PREDICATES), size))
    return tuple(sorted(programs, key=lambda program: (program.cost, canonical(program.payload))))


CATALOG = _enumerate()
GRAMMAR_DIGEST = digest(SPEC)


def check_request(request):
    if (type(request) is not dict or set(request) != {"obligation_id", "grammar", "cost_bound"}
            or type(request["obligation_id"]) is not str or not request["obligation_id"]
            or request["grammar"] != GRAMMAR or type(request["cost_bound"]) is not int
            or not 1 <= request["cost_bound"] <= SPEC["maximum_cost"]):
        raise ValueError("expected only an obligation ID, registered grammar and bounded cost")
    return dict(request)


def search_rule(request, examples, *, pin_digest, max_executions, deadline=None):
    """Run the finite catalog in cost order. The oracle enters only through the host."""
    request = check_request(request)
    if type(max_executions) is not int or max_executions < 0:
        raise ValueError("invalid execution limit")
    cases = tuple(sorted(examples, key=lambda case: (len(case.rows), canonical(case.inputs), case.case_id)))
    if not cases or len({case.case_id for case in cases}) != len(cases):
        raise ValueError("oracle must register distinct examples")
    catalog = tuple(program for program in CATALOG if program.cost <= request["cost_bound"])
    results = []
    started = executions = partial = 0
    stop = "exhausted"
    best = None
    for program in catalog:
        counterexample = None
        partial = 0
        for case in cases:
            if executions == max_executions:
                stop = "execution_limit"
                break
            if deadline is not None and monotonic() >= deadline:
                stop = "deadline"
                break
            if partial == 0:
                started += 1
            actual = program.evaluate(case.rows)
            executions += 1
            partial += 1
            if actual != case.expected:
                counterexample = {"case_id": case.case_id, "expected": case.expected,
                                  "actual": actual, "rows": case.inputs}
                break
        if stop != "exhausted":
            break
        entry = {"program_digest": digest(program.payload), "cost": program.cost,
                 "executions": partial, "counterexample": counterexample}
        results.append(entry)
        partial = 0
        if counterexample is None and best is None:
            best = {"program": program.payload, "program_digest": entry["program_digest"],
                    "cost": program.cost, "verified_cases": len(cases)}
    remaining = catalog[len(results):]
    return {
        "schema": "nano.repair-search-proof/v1", "request": request,
        "grammar_digest": GRAMMAR_DIGEST, "pin_digest": pin_digest,
        "oracle_digest": digest([{"id": case.case_id, "rows": case.inputs, "expected": case.expected}
                                 for case in cases]),
        "oracle_cases": len(cases), "catalog_size": len(CATALOG),
        "catalog_digest": digest([program.payload for program in CATALOG]),
        "generated_in_bound": len(catalog), "duplicates": 0,
        "outside_cost_bound": len(CATALOG) - len(catalog),
        "started": started, "completed": len(results), "executions": executions,
        "stop": stop, "best_verified": best, "minimal_within_grammar_and_oracle": best is not None,
        "cheaper_eliminated": sum(entry["counterexample"] is not None and entry["cost"] < best["cost"]
                                  for entry in results) if best else 0,
        "unproved": {"remaining_candidates": len(remaining), "next_ordinal": len(results) + 1 if remaining else None,
                     "next_cost": remaining[0].cost if remaining else None,
                     "next_program_digest": digest(remaining[0].payload) if remaining else None,
                     "partial_executions": partial},
        "results": results,
    }


def check_proof(proof, request, examples, *, pin_digest, max_executions):
    """Replay a retained proof against the host's original inputs and limit."""
    if (type(proof) is not dict or type(proof.get("executions")) is not int
            or not 0 <= proof["executions"] <= max_executions):
        raise ValueError("invalid repair search execution count")
    if proof.get("stop") == "execution_limit" and proof["executions"] != max_executions:
        raise ValueError("invalid execution-limit claim")
    replay = search_rule(request, examples, pin_digest=pin_digest, max_executions=proof["executions"])
    if proof.get("stop") == "deadline" and replay["stop"] == "execution_limit":
        replay["stop"] = "deadline"
    if canonical(replay) != canonical(proof):
        raise ValueError("repair search proof differs from bounded replay")
    return replay["best_verified"]


def run_checked(program, rows, cutoff_ms):
    """Replay the checked verdict fold through the installed Nano Watchdog VM."""
    from nano.runtime import SignalFrame
    from nano.watchdog import BOOLEAN_DOMAIN, WatchdogSignalSpecV1, compile_watchdog, evaluate_watchdog
    from nano.watchdog.replay import replay_watchdog

    names = {"closure_vote": CLOSURE, "fault_vote": FAULT}
    signals = tuple(WatchdogSignalSpecV1(
        name=name, unit="boolean", source="bound repair status", required=True,
        freshness_limit_ms=1000, description=name, value_domain=BOOLEAN_DOMAIN,
        normalization="0 absent, 1 present",
    ) for name in names)
    artifact = compile_watchdog("""strategy RepairReview {
        agent EvidenceReview
        every 1s {
            if closure_vote == 1 and fault_vote == 0 { observe() }
            if closure_vote == fault_vote { pause() }
        }
    }""", watchdog_id="repair_evidence_shadow", revision=1, signals=signals, risk_class="shadow")
    statuses = program.statuses(rows)
    frame = SignalFrame(timestamps=(cutoff_ms,), signals={
        name: (int(status in statuses),) for name, status in names.items()
    })
    receipt = evaluate_watchdog(artifact, frame, created_at=cutoff_ms)
    replay_watchdog(artifact, receipt)
    if not receipt.is_evaluated:
        raise ValueError("Nano Watchdog did not evaluate the repair rule")
    verdict = {(): FAULT, ("OBSERVE",): CLOSURE, ("PAUSE",): UNKNOWN}[
        tuple(intent.action for intent in receipt.proposed_intents)]
    if verdict != program.evaluate(rows):
        raise ValueError("checked verdict differs from the repair grammar")
    return verdict, receipt.to_dict()
