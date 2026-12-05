"""Check retained choices, abstention receipts and pair summaries without new trials."""
import csv
import gzip
import json
import sys
from collections import defaultdict
from pathlib import Path
from .abstention_policy import TrialOrder
from .abstention_replay import ARMS, SEEDS, cohort
from .executor import catalog
from .matched_analysis import paired_interval
from .matched_policy import matched_policy
from .policy import Budget, Feedback


def verify(directory):
    _, features = catalog()
    groups = defaultdict(list)
    trace = directory/"trial-trace.jsonl"
    data = trace.read_bytes() if trace.exists() else gzip.decompress(trace.with_suffix(".jsonl.gz").read_bytes())
    for line in data.splitlines():
        r = json.loads(line)
        groups[r["case"],r["seed"],r["arm"]].append(r)
    pairs, eligible, coverage = [], 0, 0
    examples = {}
    with (directory/"paired-results.csv").open() as f:
        records = list(csv.DictReader(f))
    assert {(r["case"],int(r["seed"])) for r in records} == {(c.name,s) for c in cohort() for s in SEEDS}
    assert len(records) == len(cohort())*len(SEEDS)
    for rec in records:
        pair = {}
        for arm in ARMS:
            rows = groups.pop((rec["case"],int(rec["seed"]),arm))
            p = TrialOrder(arm,features,int(rec["seed"]))
            reference = matched_policy({"A":"R1_NEUTRAL","N":"R1_NEUTRAL"}.get(arm,arm),int(rec["seed"]),features)
            remaining = list(sorted(features))
            history, latest = [], None
            for t,r in enumerate(rows,1):
                assert r["trial"] == t and r["public_feedback"] == latest
                budget = Budget(5-t,250_000_000)
                if r["selected_id"] is None:
                    assert r["timeout"]
                    break
                order, decision = p.choose(remaining,latest,budget)
                ref = reference.order({},remaining,history,budget)
                assert all(r[k] == v for k,v in decision.items())
                if arm != "A" or r["decision"] == "ABSTAIN":
                    assert ref == order
                if arm == "A" and t>1:
                    eligible += 1
                    coverage += r["reason"]=="MATCH_UNVERIFIED"
                remaining.remove(order[0])
                result = r["verifier_receipt"]
                if result is None:
                    assert r["timeout"]
                    break
                if result["verified"] or r["timeout"]:
                    assert t==len(rows)
                latest = dict(candidate_id=order[0],public_match=result["public_match"],receipt_digest=result["receipt_digest"])
                history.append(Feedback(order[0],result["public_match"]))
            last = rows[-1]
            solved = not last["timeout"] and last["verifier_receipt"]["verified"]
            first = len(rows) if solved else None
            assert str(first or "miss")==rec[arm+"_first_solve"]
            assert int(rec[arm+"_capped_attempts"])==(first or 5)
            assert int(rec[arm+"_timeouts"])==int(last["timeout"])
            assert int(rec[arm+"_abstentions"])==sum(r["reason"]=="MATCH_UNVERIFIED" for r in rows)
            pair[arm] = dict(first_verified=first,lineage=rec["lineage"],rows=rows)
        assert len({p["rows"][0]["selected_id"] for p in pair.values()})==1
        gain = (pair["R1"]["first_verified"] or 5)-(pair["A"]["first_verified"] or 5)
        for a,b in zip(pair["A"]["rows"],pair["R1"]["rows"]):
            if a["selected_id"] != b["selected_id"]:
                if gain and a["reason"]=="MATCH_UNVERIFIED":
                    examples.setdefault("help" if gain>0 else "hurt", [rec["case"],rec["seed"],a["trial"],gain,a["selected_id"],b["selected_id"]])
                break
        pairs.append(pair)
    assert not groups
    print("pairs, eligible decisions, abstentions",len(pairs),eligible,coverage)
    print("examples",examples)
    for arm in ARMS:
        print(arm,"timeouts",sum(int(r[arm+"_timeouts"]) for r in records))
        if arm!="A":
            print(paired_interval(pairs,"A",arm))


if __name__ == "__main__":
    verify(Path(sys.argv[1]))

