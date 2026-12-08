"""Restore publisher key order for an existing frozen TaskBench experiment.

The original runner, tokenizer, prompt checks, manifest and journals stay intact.
Only shared descriptions' dictionary order is recovered from hash-pinned sources.
"""

import argparse
import hashlib
import json
import sys
from functools import lru_cache
from pathlib import Path


def restored_shared(experiment, resources, saved):
    source = experiment.manifest["tracks"]["taskbench"]["source"]
    units = source["evidence"]["units"]
    result = {}
    for domain in saved:
        relative = f"data_{domain}/tool_desc.json"
        url = (
            f"https://huggingface.co/datasets/{source['repository']}/resolve/"
            f"{source['revision']}/{relative}"
        )
        matches = [unit for unit in units if unit["url"] == url]
        if len(matches) != 1:
            raise ValueError("Missing unambiguous frozen source binding: " + relative)
        content = (resources / relative).read_bytes()
        if hashlib.sha256(content).hexdigest() != matches[0]["sha256"]:
            raise ValueError("Publisher source checksum mismatch: " + relative)
        result[domain] = json.loads(content)["nodes"]
        if result[domain] != saved[domain]:
            raise ValueError("Recovery would change tool values, not just key order: " + domain)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "worker"))
    parser.add_argument("--root", type=Path, required=True)
    parser.add_argument("--resources", type=Path, default=Path(__file__).resolve().parent)
    parser.add_argument("--plan", type=Path)
    parser.add_argument("--task-index", type=int)
    parser.add_argument("--image", type=Path)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--cache", type=Path)
    args = parser.parse_args()
    # Import the uploaded, hash-verified runner, never the working repository copy.
    sys.path.insert(0, str(args.root.resolve()))
    from src.evaluation import diversity

    class RecoveredExperiment(diversity.Experiment):
        @lru_cache(maxsize=None)
        def data(self, track):
            items, shared = super().data(track)
            if track == "taskbench":
                shared = restored_shared(self, args.resources, shared)
            return items, shared

    experiment = RecoveredExperiment(args.root)
    experiment.verify()
    if args.action == "check":
        from transformers import AutoTokenizer

        items, shared = experiment.data("taskbench")
        examples = [next(item for item in items if item["domain"] == d) for d in shared]
        checked = 0
        for key in experiment.manifest["tracks"]["taskbench"]["model_keys"]:
            model = experiment.models[key]
            tokenizer = AutoTokenizer.from_pretrained(
                experiment.root / "tokenizers" / key / model["revision"],
                local_files_only=True,
                trust_remote_code=False,
            )
            expected = {
                row["id"]: row
                for row in diversity.read_json(
                    experiment.root / "tracks/taskbench" / f"prompts-{key}.json"
                )
            }
            for item in examples:
                actual = diversity.render(tokenizer, model, item, shared)
                if {k: v for k, v in actual.items() if k != "rendered_prompt"} != expected[
                    item["id"]
                ]:
                    raise ValueError("Recovered prompt does not match frozen tokens: " + key)
                checked += 1
        print(
            json.dumps(
                {
                    "status": "verified",
                    "suite_sha256": experiment.identifier,
                    "model_domain_checks": checked,
                    "model_weights_loaded": False,
                }
            )
        )
        return

    if args.plan is None or args.task_index is None or args.task_index < 0:
        parser.error("worker requires --plan and a nonnegative --task-index")
    if any(value is None for value in (args.output, args.cache, args.image)):
        parser.error("worker requires --output, --cache and --image")
    args.plan.resolve().relative_to((experiment.root / "plans").resolve())
    receipt = diversity.read_json(args.plan.with_suffix(".json"))
    if receipt["suite_sha256"] != experiment.identifier or receipt[
        "plan_sha256"
    ] != diversity.sha256(args.plan):
        raise ValueError("Task plan changed")
    track, model, chunk = args.plan.read_text().splitlines()[args.task_index].split("\t")
    if track != "taskbench":
        raise ValueError("This recovery is restricted to TaskBench")
    print(
        "Restoring pinned publisher key order; all original prompt/token checks remain active.",
        flush=True,
    )
    result, code = diversity.run(
        experiment, args.output, args.cache, args.image, track, model, int(chunk)
    )
    print(json.dumps(result, indent=2))
    raise SystemExit(code)


if __name__ == "__main__":
    main()
