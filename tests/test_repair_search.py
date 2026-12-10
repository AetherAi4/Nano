from copy import deepcopy
from itertools import product
from time import monotonic

import pytest

from nano.repair_search import (
    CLOSURE, FAULT, GRAMMAR, PREDICATES, UNKNOWN, Example, Program, Row,
    check_proof, run_checked, search_rule,
)


REQUEST = {"grammar": GRAMMAR, "obligation_id": "status-A", "cost_bound": 7}
PREFIX = "sha256:" + "0" * 64
MATCH = (True,) * len(PREDICATES)


def test_catalog_and_indispensable_predicates():
    examples = [Example("missing", (), UNKNOWN)]
    for status in (CLOSURE, FAULT):
        examples.append(Example(status, (Row(MATCH, status),), status))
        for index in range(len(PREDICATES)):
            row = Row(MATCH[:index] + (False,) + MATCH[index + 1:], status)
            examples.append(Example(f"{status}-{index}", (row,), UNKNOWN))
    result = search_rule(REQUEST, examples, pin_digest=PREFIX, max_executions=9000)
    assert result["completed"] == 64 and result["cheaper_eliminated"] == 63
    best = check_proof(result, REQUEST, examples, pin_digest=PREFIX, max_executions=9000)
    assert best["program"] == {"all": sorted(PREDICATES)}


def test_bounded_proof_rejects_invented_minimality_and_retains_candidate():
    examples = [Example("missing", (), UNKNOWN)]
    limited = search_rule(REQUEST, examples, pin_digest=PREFIX, max_executions=1)
    assert limited["best_verified"]["cost"] == 1
    assert limited["unproved"]["next_cost"] == 2
    assert limited["unproved"]["remaining_candidates"] == 63
    assert check_proof(limited, REQUEST, examples, pin_digest=PREFIX, max_executions=1)
    expired = search_rule(REQUEST, examples, pin_digest=PREFIX, max_executions=1, deadline=monotonic() - 1)
    assert expired["stop"] == "deadline" and expired["best_verified"] is None
    amended = deepcopy(expired)
    amended["minimal_within_grammar_and_oracle"] = True
    with pytest.raises(ValueError, match="differs"):
        check_proof(amended, REQUEST, examples, pin_digest=PREFIX, max_executions=1)


@pytest.mark.parametrize("healthy,fault", product((False, True), repeat=2))
def test_installed_watchdog_fold(healthy, fault):
    rows = tuple(Row(MATCH, status) for enabled, status in ((healthy, CLOSURE), (fault, FAULT)) if enabled)
    rule = Program.parse({"all": list(PREDICATES)})
    verdict, receipt = run_checked(rule, rows, 100_000)
    assert verdict == rule.evaluate(rows)
    assert receipt["input_state"] == "OK"
