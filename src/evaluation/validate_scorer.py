"""Validate the pinned matcher and JSON adapter using synthetic development cases."""

import argparse
import json
from pathlib import Path

from src.config import PROJECT_ROOT
from src.evaluation.adapter import ADAPTER_ID, messages_for
from src.evaluation.bfcl_scorer import SCORER_ID, score_output, upstream_provenance
from src.evaluation.preflight import file_hash

FIXTURES = PROJECT_ROOT / "data/sample/evaluation_cases.json"


def validate_scorer(path=FIXTURES):
    spec = json.loads(Path(path).read_text())
    cases = spec["cases"]
    if not cases or len({case["id"] for case in cases}) != len(cases):
        raise ValueError("Scorer fixtures must have unique IDs")
    results = []
    for case in cases:
        messages_for(case["item"])
        observed = score_output(case["item"], case["output"])
        passed = (
            observed["passed"] == case["expected_passed"]
            and observed["parseable"] == case["expected_parseable"]
        )
        results.append({"id": case["id"], "passed": passed, "observed": observed})
    report = {
        "status": "passed" if all(r["passed"] for r in results) else "failed",
        "purpose": "Synthetic scorer/adapter validation; not model benchmark accuracy.",
        "adapter_id": ADAPTER_ID,
        "scorer_id": SCORER_ID,
        "fixtures_sha256": file_hash(Path(path)),
        "upstream": upstream_provenance(),
        "cases_passed": sum(r["passed"] for r in results),
        "cases_total": len(results),
        "results": results,
        "abstention_rule": "Only valid calls=[] earns credit; malformed/text responses fail. This differs from upstream decoder-failure credit.",
    }
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        type=Path,
        default=PROJECT_ROOT / "data/processed/evaluation/scorer_validation.json",
    )
    args = parser.parse_args()
    report = validate_scorer()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, indent=2) + "\n")
    print(
        json.dumps(
            {key: report[key] for key in ("status", "cases_passed", "cases_total")}, indent=2
        )
    )
    raise SystemExit(int(report["status"] != "passed"))


if __name__ == "__main__":
    main()
