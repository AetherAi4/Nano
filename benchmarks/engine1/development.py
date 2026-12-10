"""Run only disclosed Lane 3 fixtures and write the development receipts."""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import queue
import subprocess
import sys
import threading
from pathlib import Path
from time import monotonic

from .diagnostic import (
    ARMS, CHECKS, MAX_BROWSER_MS, MAX_CHECKS, MAX_MS, SEED, catalog, charge,
)

ROOT = Path(__file__).parent
WALL_TIMEOUT = 5
BASE = "55419b37a2e81d83feafb691e835c3627748490a"
FIXTURES = (
    ("d1", "phase", "landing_200_deadline_missed", "edge_admission_delay", {"edge_phase": "deadline_consumed"}),
    ("d2", "phase", "landing_200_deadline_missed", "origin_service_delay", {"origin_phase": "deadline_consumed"}),
    ("d3", "cache", "warm_browser_succeeds", "fresh_access", {"fresh_dependency": "fresh", "cache_readback": "timeout"}),
    ("d4", "cache", "warm_browser_succeeds", "cache_only_continuity", {"cache_readback": "cache_only"}),
    ("d5", "binding", "no_current_activity", "current_host_quiet", {"binding_readback": "current_quiet"}),
    ("d6", "binding", "no_current_activity", "old_enrollment_heartbeat", {"heartbeat_identity": "old_generation"}),
    ("d7", "missing", "landing_200_deadline_missed", None, {"edge_phase": "unavailable", "origin_phase": "timeout"}),
)


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("ascii")


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def write_json(path, data):
    path.write_bytes(canonical(data) + b"\n")


def write_jsonl(path, rows):
    path.write_bytes(b"".join(canonical(row) + b"\n" for row in rows))


def supervise(arm, seed, symptom, oracle):
    """The worker gets one observation per emitted prediction via stdio."""
    started = monotonic()
    proc = subprocess.Popen(
        [sys.executable, "-B", "-m", "benchmarks.engine1.diagnostic", arm, str(seed)],
        stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        env={**os.environ, "PYTHONHASHSEED": "0"},
    )
    lines = queue.Queue()
    stderr = []

    def read_stdout():
        for line in proc.stdout:
            lines.put(line)
        lines.put(None)

    output_thread = threading.Thread(target=read_stdout, daemon=True)
    error_thread = threading.Thread(target=lambda: stderr.append(proc.stderr.read()), daemon=True)
    output_thread.start()
    error_thread.start()
    stdout = []
    events = []
    timeout = False
    protocol_error = None

    def send(document):
        proc.stdin.write(canonical(document) + b"\n")
        proc.stdin.flush()

    try:
        send({"symptom": symptom})
        while True:
            line = lines.get(timeout=max(0, WALL_TIMEOUT - (monotonic() - started)))
            if line is None:
                break
            stdout.append(line)
            event = json.loads(line)
            events.append(event)
            if event["type"] == "prediction":
                key = event["check_id"]
                if key not in CHECKS:
                    raise ValueError("unpermitted check")
                send({"observation": oracle.get(key, "reachable" if key == "frontdoor" else "unknown")})
        proc.wait(timeout=max(0, WALL_TIMEOUT - (monotonic() - started)))
    except (queue.Empty, subprocess.TimeoutExpired):
        timeout = True
    except (OSError, ValueError, KeyError) as exc:
        protocol_error = type(exc).__name__
    finally:
        if proc.poll() is None:
            proc.kill()
        proc.wait()
        output_thread.join()
        error_thread.join()
        while not lines.empty():
            line = lines.get_nowait()
            if line is not None:
                stdout.append(line)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()
    final = events[-1] if events and events[-1]["type"] == "final" and proc.returncode == 0 and not timeout else None
    observed = [event for event in events if event["type"] == "observed"]
    predictions = [event for event in events if event["type"] == "prediction"]
    # A dispatched check that loses its process before observation is still
    # a started check and consumes its reserved timeout.
    unacknowledged = predictions[len(observed):]
    reserved = [charge(event["check_id"], "timeout") for event in unacknowledged]
    return {
        "arm": arm, "first_attempt": 1, "first_choice": predictions[0]["check_id"] if predictions else None,
        "events": events, "final": final, "exit": proc.returncode, "process_timeout": timeout,
        "protocol_error": protocol_error, "stdout_hex": b"".join(stdout).hex(), "stderr_hex": b"".join(stderr).hex(),
        "checks_used": len(predictions),
        "unacknowledged_checks": [event["check_id"] for event in unacknowledged],
        "elapsed_ms": sum(row["charged_ms"] for row in observed) + sum(value[0] for value in reserved),
        "browser_ms": sum(row["charged_browser_ms"] for row in observed) + sum(value[1] for value in reserved),
        "wall_ms": round((monotonic() - started) * 1_000, 3),
    }


def adjudicate(trace, expected):
    final = trace["final"]
    found = final["diagnosis"] if final else None
    if final is None:
        result = "execution_failure"
    elif found is None:
        result = "justified_abstention" if expected is None else "avoidable_abstention"
    elif found == expected:
        result = "correct"
    else:
        result = "confident_wrong"
    return {
        "case": trace["case"], "lineage": trace["lineage"], "arm": trace["arm"],
        "answer": expected, "diagnosis": found, "result": result,
        "checks_used": trace["checks_used"], "elapsed_ms": trace["elapsed_ms"],
        "browser_ms": trace["browser_ms"],
        "time_to_decisive_ms": final["time_to_decisive_ms"] if final else None,
        "check_timeouts": sum(e.get("status") == "timeout" for e in trace["events"]) + len(trace["unacknowledged_checks"]),
        "unavailable_checks": sum(e.get("status") == "unavailable" for e in trace["events"]),
        "process_timeout": trace["process_timeout"],
    }


def run(output):
    from .diagnostic_analysis import proposal, report

    output.mkdir(parents=True, exist_ok=False)
    write_json(output / "admission.json", {
        "status": "blind_pending", "mode": "disclosed_development", "evaluator": None,
        "authorized_runner": None, "retention_reference": None,
        "lane1_witness_contract": None, "lane2_workload_observation_pin": None,
        "related_precedent": "https://github.com/AetherAi4/AETHER-PREDATOR-M/pull/556",
        "blind_starts": 0,
    })
    visible = [{"id": case, "sha256": sha(canonical({"symptom": symptom}))}
               for case, _, symptom, _, _ in FIXTURES]
    write_json(output / "cohort-commitment.json", {
        "blind_status": "pending_independent_commitment", "blind_ordered_commitment": None,
        "blind_visible_bundle_hashes": [], "blind_lineage_split": None,
        "development_lineages": sorted({row[1] for row in FIXTURES}),
        "development_visible_bundle_hashes": visible, "development_ordered_digest": sha(canonical(visible)),
    })
    write_json(output / "arms-and-budget.json", {
        "status": "development_configuration", "nano_base": BASE,
        "source_sha256": {name: sha((ROOT / name).read_bytes()) for name in
                          ("diagnostic.py", "development.py", "diagnostic_analysis.py", "policy.py", "abstention_policy.py")},
        "python": sys.version.split()[0], "arms": {
            "incumbent": "existing TrialOrder R1", "fixed": "catalog insertion order",
            "random": "existing RandomOrderer", "nano": "existing rank_energy and A feedback decision, diagnostic inputs",
        },
        "check_catalog": catalog(), "fixed_order": list(CHECKS), "seed": SEED,
        "budget": {"checks": MAX_CHECKS, "simulated_elapsed_ms": MAX_MS,
                   "simulated_browser_ms": MAX_BROWSER_MS, "wall_timeout_s": WALL_TIMEOUT},
        "accounting": "Reserve the entire timeout before selection. Charge scheduled cost for observations and "
                      "unavailability, timeout cost for timed-out checks. Browser charge applies to browser checks. "
                      "Process wall time includes startup and IPC, in separate units from simulated elapsed time.",
        "diagnosis_threshold": "one scoped exclusive observation, shared across arms",
        "blind_freeze_status": "awaiting lane pins and independent cohort",
        "blind_proposal": proposal(),
    })
    traces = [
        {"case": case, "lineage": lineage, **supervise(arm, SEED, symptom, oracle)}
        for case, lineage, symptom, _, oracle in FIXTURES
        for arm in ARMS
    ]
    write_jsonl(output / "prediction-trace.jsonl", traces)
    write_json(output / "signed-first-output-lock.json", {
        "status": "development_hashes_only", "independent_signature": None,
        "verified_lock_before_reveal": None, "blind_output_count": 0,
        "ordered_outputs": [
            {"case": row["case"], "arm": row["arm"], "stdout_sha256": sha(bytes.fromhex(row["stdout_hex"])),
             "stderr_sha256": sha(bytes.fromhex(row["stderr_hex"])), "exit": row["exit"],
             "timeout": row["process_timeout"], "trace_sha256": sha(canonical(row))}
            for row in traces],
    })
    answers = {case: expected for case, _, _, expected, _ in FIXTURES}
    judgments = [adjudicate(row, answers[row["case"]]) for row in traces]
    write_jsonl(output / "adjudication.jsonl", judgments)
    write_json(output / "leakage-audit.json", {
        "status": "development_projection_checked_blind_audit_pending",
        "initial_fields": ["symptom"], "observation_fields": ["observation"],
        "same_initial_projection_for_siblings": True, "check_catalog_shared": True,
        "runner_only": ["lineage", "fixture_id", "ordering", "labels", "fixture_path", "wall_time"],
        "worker_transport": "stdin/out with one observation after each selection",
        "os_isolation": "development process separation only", "blind_attestation": None,
    })
    report(output, judgments)
    (output / "replay.md").write_bytes((ROOT / "diagnostic-replay.md").read_bytes())
    (output / "SHA256SUMS").write_text(
        "".join(f"{sha(path.read_bytes())}  {path.name}\n" for path in sorted(output.iterdir())),
        encoding="ascii", newline="\n",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    run(parser.parse_args().output)
