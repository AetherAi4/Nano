"""A finite proposal grammar that lowers to the existing Nano Watchdog VM."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from hashlib import sha256
from importlib.resources import files
from itertools import combinations, permutations
import json

from . import BOOLEAN_DOMAIN, WatchdogSignalSpecV1, compile_watchdog

_GRAMMAR = files(__package__).joinpath("evidence_retraction_grammar.json").read_bytes()
_CONTRACT = json.loads(_GRAMMAR)
PREDICATES = tuple(_CONTRACT["predicates"])
VERDICTS = tuple(_CONTRACT["result"])
GRAMMAR_DIGEST = "sha256:" + sha256(_GRAMMAR).hexdigest()
PROPOSALS = {"active": None, "withdrawn": "OBSERVE", "indeterminate": "PAUSE"}


def canonical_json(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False)


def digest(value):
    return "sha256:" + sha256(canonical_json(value).encode("ascii")).hexdigest()


@dataclass(frozen=True)
class Proposal:
    predicates: tuple[str, ...] = ()
    branches: tuple[str, ...] = ()
    guard: str = "always"
    literal: str | None = None

    @property
    def expression(self):
        if self.literal is not None:
            return {"verdict": self.literal}
        return {"and": list(self.predicates), "branches": list(self.branches), "guard": self.guard}

    @property
    def cost(self):
        return 1 if self.literal is not None else 5 + len(self.predicates) + (self.guard == "fault_ready")

    def predict(self, *, fault_ready, facts):
        """Evaluate a validated proposal over the declared abstract input domain."""
        if self.literal is not None:
            return self.literal
        if self.guard == "fault_ready" and not fault_ready:
            return "indeterminate"
        values = tuple(facts[predicate] for predicate in self.predicates)
        branch = 0 if False in values else 2 if None in values else 1
        return self.branches[branch]


def parse_proposal(expression):
    """Type-check the common JSON interface and return its canonical AST."""
    if type(expression) is not dict:
        raise ValueError("a proposal must be a JSON object")
    if set(expression) == {"verdict"} and expression["verdict"] in VERDICTS:
        return Proposal(literal=expression["verdict"])
    if set(expression) != {"and", "branches", "guard"}:
        raise ValueError("unknown proposal shape")
    predicates, branches, guard = expression["and"], expression["branches"], expression["guard"]
    if (type(predicates) is not list or len(predicates) > len(PREDICATES)
            or any(name not in PREDICATES for name in predicates)):
        raise ValueError("undeclared predicate or conjunction too large")
    if (type(branches) is not list or len(branches) != 3
            or any(verdict not in VERDICTS for verdict in branches)
            or len(set(branches)) != 3):
        raise ValueError("triage must name each verdict exactly once")
    if guard not in ("always", "fault_ready"):
        raise ValueError("unknown readiness guard")
    proposal = Proposal(tuple(sorted(set(predicates))), tuple(branches), guard)
    if proposal.cost > _CONTRACT["max_nodes"]:
        raise ValueError("proposal exceeds the syntax-tree bound")
    return proposal


def enumerate_proposals():
    """Return unique syntax in the frozen node-count and canonical-byte order."""
    proposals = [parse_proposal({"verdict": verdict}) for verdict in VERDICTS]
    for size in range(len(PREDICATES) + 1):
        for subset in combinations(PREDICATES, size):
            for branches in permutations(VERDICTS):
                for guard in ("always", "fault_ready"):
                    proposals.append(parse_proposal({
                        "and": list(subset), "branches": list(branches), "guard": guard,
                    }))
    return sorted(proposals, key=lambda p: (p.cost, canonical_json(p.expression)))


def catalog():
    items = [
        {"id": digest(p.expression), "cost": p.cost, "expression": p.expression}
        for p in enumerate_proposals()
    ]
    return {"schema": "nano.synthesis-catalog/v1", "grammar_digest": GRAMMAR_DIGEST,
            "order": _CONTRACT["cost_order"], "candidates": items}


def _conditions(proposal):
    if proposal.literal is not None:
        return {proposal.literal: "1 == 1"} if PROPOSALS[proposal.literal] else {}
    false_terms = [f"({p}_known == 1 and {p}_value == 0)" for p in proposal.predicates]
    true_terms = [f"({p}_known == 1 and {p}_value == 1)" for p in proposal.predicates]
    is_false = " or ".join(false_terms) or "1 == 0"
    is_true = " and ".join(true_terms) or "1 == 1"
    tests = (f"({is_false})", f"({is_true})", f"not ({is_false}) and not ({is_true})")
    conditions = dict(zip(proposal.branches, tests))
    if proposal.guard == "fault_ready":
        conditions = {verdict: f"fault_ready == 1 and ({condition})"
                      for verdict, condition in conditions.items()}
        conditions["indeterminate"] = f"fault_ready == 0 or ({conditions['indeterminate']})"
    return conditions


def source_and_signals(expression):
    """Lower the typed AST. Unknown uses a presence channel and a neutral payload."""
    proposal = parse_proposal(expression)
    names = [f"{p}_{suffix}" for p in proposal.predicates for suffix in ("known", "value")]
    if proposal.guard == "fault_ready":
        names.append("fault_ready")
    signal_specs = tuple(
        WatchdogSignalSpecV1(
            name=name, unit="boolean", source="receiver-bound synthetic evidence facts",
            required=True, freshness_limit_ms=1000, description=name,
            value_domain=BOOLEAN_DOMAIN, normalization="receiver attests 0 or 1",
        )
        for name in names
    )
    conditions = _conditions(proposal)
    lines = ["strategy EvidenceRetraction {", "    agent EvidenceReview", "    every 1s {"]
    for verdict, action in PROPOSALS.items():
        if action is None:
            continue
        test = conditions.get(verdict, "1 == 0")
        lines.append(f"        if {test} {{ {action.lower()}() }}")
    lines.extend(("    }", "}", ""))
    return "\n".join(lines), signal_specs


def admit(expression):
    source, signals = source_and_signals(expression)
    return compile_watchdog(source, watchdog_id="evidence_retraction_shadow", revision=1,
                            signals=signals, risk_class="shadow")


def channels(artifact, *, fault_ready, facts):
    if (type(fault_ready) is not bool or set(facts) != set(PREDICATES)
            or any(value is not None and type(value) is not bool for value in facts.values())):
        raise ValueError("facts lie outside the declared input domain")
    published = {"fault_ready": int(fault_ready)}
    for name, value in facts.items():
        published[f"{name}_known"] = int(value is not None)
        published[f"{name}_value"] = int(value is True)
    return {signal.name: (published[signal.name],) for signal in artifact.signals}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--catalog", action="store_true")
    group.add_argument("--proposal", help="typed expression JSON, emitted as Nano source")
    args = parser.parse_args()
    if args.catalog:
        print(canonical_json(catalog()))
    else:
        print(source_and_signals(json.loads(args.proposal))[0], end="")


if __name__ == "__main__":
    main()
