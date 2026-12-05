"""Optional bridge to the existing pinned Model 1 greedy consumer."""
from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from pathlib import Path
from time import perf_counter_ns, process_time_ns
from unittest.mock import patch

from nano.watchdog import canonical_json

from .policy import CPU_NS

MODEL_REVISION = "6572626ee9f8517f0679016defadff0e9ec31a85"
MAX_NEW_TOKENS = 96
MODEL_CONFIG = {"consumer_revision": MODEL_REVISION, "batch": 1, "shots": 0,
                "do_sample": False, "max_new_tokens": MAX_NEW_TOKENS,
                "dtype": "bfloat16", "chat_template_kwargs": {"enable_thinking": False}}


def _files_digest(root):
    manifest = {}
    for path in sorted(root.rglob("*")):
        if path.is_file():
            with path.open("rb") as stream:
                sha = hashlib.sha256()
                for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                    sha.update(chunk)
            manifest[path.relative_to(root).as_posix()] = sha.hexdigest()
    return hashlib.sha256(canonical_json(manifest).encode("ascii")).hexdigest()


@contextmanager
def open_model(allocation_path):
    allocation = json.loads(allocation_path.read_text(encoding="utf-8"))
    checkout = Path(allocation["checkout"]).resolve(strict=True)
    model_dir = Path(allocation["model_dir"]).resolve(strict=True)
    if not isinstance(allocation["allocation_ref"], str) or not allocation["allocation_ref"].strip():
        raise ValueError("an existing approved local allocation reference is required")
    sha = subprocess.check_output(["git", "-C", str(checkout), "rev-parse", "HEAD"], text=True).strip()
    if sha != MODEL_REVISION:
        raise ValueError("Model 1 checkout must match the frozen consumer revision")
    subprocess.run(["git", "-C", str(checkout), "diff", "--quiet", "HEAD"], check=True)
    model_digest = _files_digest(model_dir)
    if model_digest != allocation["model_tree_sha256"]:
        raise ValueError("model directory digest differs from the approved allocation")
    startup_wall, startup_cpu = perf_counter_ns(), process_time_ns()
    with patch.dict(os.environ, {"HF_HUB_OFFLINE": "1", "TRANSFORMERS_OFFLINE": "1"}):
        sys.path.insert(0, str(checkout))
        try:
            from model.pm1.train.lora9b import CONFIG_9B, model_generator
            from transformers.generation.utils import GenerationMixin
            import torch
            import transformers

            config = {**CONFIG_9B, "dtype": MODEL_CONFIG["dtype"],
                      "chat_template_kwargs": MODEL_CONFIG["chat_template_kwargs"]}
            generate = model_generator(model_dir, config=config, batch=1, max_new_tokens=MAX_NEW_TOKENS)
            metadata = {**MODEL_CONFIG, "model_tree_sha256": model_digest,
                        "allocation_ref": allocation["allocation_ref"], "torch": str(torch.__version__),
                        "transformers": transformers.__version__, "startup_cpu_ns": process_time_ns() - startup_cpu,
                        "startup_wall_ns": perf_counter_ns() - startup_wall}
            yield ModelConsumer(generate, GenerationMixin, metadata)
        finally:
            sys.path.remove(str(checkout))


class ModelConsumer:
    def __init__(self, generate, generation_class, metadata):
        self.generate = generate
        self.generation_class = generation_class
        self.metadata = metadata

    def select(self, checkpoint, ordering, features):
        prompt = ("Select one watchdog candidate. Reply with the exact candidate ID only.\n"
                  + canonical_json({"checkpoint": checkpoint,
                                    "ordered_candidates": [{"id": key, "guards": list(features[key].guards)}
                                                           for key in ordering]}))
        original = self.generation_class.generate
        usage = []

        def metered(instance, *args, **kwargs):
            output = original(instance, *args, **kwargs)
            input_ids = kwargs["input_ids"]
            start = input_ids.shape[1]
            reply = output[0, start:].tolist()
            eos = instance.generation_config.eos_token_id
            stops = {eos} if isinstance(eos, int) else set(eos or ())
            count = next((i + 1 for i, token in enumerate(reply) if token in stops), len(reply))
            usage.append((int(kwargs["attention_mask"].sum().item()), count))
            return output

        start_wall = perf_counter_ns()
        with patch.object(self.generation_class, "generate", metered):
            replies = self.generate([prompt])
        elapsed = perf_counter_ns() - start_wall
        if len(usage) != 1 or len(replies) != 1:
            raise RuntimeError("pinned consumer failed exact one-call token accounting")
        selected = replies[0].strip()
        return {"selected": selected if selected in ordering else None, "input_tokens": usage[0][0],
                "output_tokens": usage[0][1], "inference_wall_ns": elapsed, "calls": 1}


def model_replay(model, cases, references, artifacts, features, *, report=None):
    from .replay import attempt, compare, summarize

    by_case = {case.name: case for case in cases}
    runs = []
    for reference in references:
        case = by_case[reference["case"]]
        cpu, wall = process_time_ns(), perf_counter_ns()
        rows, seen = [], set()
        first, divergence, terminal = None, None, "reference_slates_exhausted"
        for trial in reference["trials"]:
            policy_cpu = trial["policy_cpu_ns"]
            charged = sum(row["policy_cpu_ns"] for row in rows)
            if process_time_ns() - cpu + charged + policy_cpu >= CPU_NS:
                terminal = "cpu_timeout"
                break
            row = {"trial": trial["trial"], "ordering": trial["ordering"],
                   "deterministic_selection": trial["selected"], "policy_cpu_ns": policy_cpu,
                   "policy_wall_ns": trial["policy_wall_ns"]}
            row.update(model.select(reference["checkpoint"], trial["ordering"], features))
            rows.append(row)
            selected = row["selected"]
            if divergence is None and selected != trial["selected"]:
                divergence = row["trial"]
            if process_time_ns() - cpu + charged + policy_cpu >= CPU_NS:
                row["status"] = terminal = "cpu_timeout"
                break
            if selected is None or selected in seen:
                row["status"] = "rejected" if selected is None else "repeat"
                continue
            seen.add(selected)
            row["result"] = attempt(case, artifacts[selected], reference["checkpoint"])
            if process_time_ns() - cpu + charged + policy_cpu >= CPU_NS:
                row["status"] = terminal = "cpu_timeout"
                break
            row["status"] = "verified" if row["result"]["verified"] else "completed"
            if row["result"]["verified"]:
                first, terminal = row["trial"], "verified"
                break
        policy_cpu = sum(row["policy_cpu_ns"] for row in rows)
        runs.append({"case": reference["case"], "lineage": reference["lineage"], "seed": reference["seed"],
                     "policy": reference["policy"], "trials": rows, "first_divergence": divergence,
                     "first_verified": first, "terminal": terminal, "policy_cpu_ns": policy_cpu,
                     "policy_wall_ns": sum(row["policy_wall_ns"] for row in rows),
                     "cpu_ns": process_time_ns() - cpu + policy_cpu, "wall_ns": perf_counter_ns() - wall})
    usage = {key: sum(row[key] for run in runs for row in run["trials"])
             for key in ("calls", "input_tokens", "output_tokens", "inference_wall_ns")}
    if report is None:
        summary = summarize(runs)
        analysis = {"summary": summary, "comparison": compare(summary)}
    else:
        analysis = report(runs)
    return {"status": "ran", "configuration": model.metadata, **usage, "runs": runs, **analysis}
