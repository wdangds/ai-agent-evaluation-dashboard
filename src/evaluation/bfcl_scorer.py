"""Unmodified pinned BFCL Python AST matching, with explicit project interface rules.

Only import wiring is supplied locally: the project prompted track preserves dotted
names, and Java/JS paths are disabled. No provider registry or inference stack loads.
The strict abstention rule is intentionally different from upstream's permissive
rule, which may credit decoder failures. This project requires valid {"calls": []}.
"""

import builtins
import json
import re
from functools import lru_cache
from types import SimpleNamespace

from src.config import PROJECT_ROOT
from src.evaluation.adapter import parse_output
from src.evaluation.preflight import file_hash

VENDOR = PROJECT_ROOT / "third_party/bfcl"
SCORER_ID = "bfcl-python-ast-strict-json-abstention-v1"
CATEGORIES = ("simple_python", "multiple", "parallel", "irrelevance")


def upstream_provenance(directory=VENDOR):
    spec = json.loads((directory / "PROVENANCE.json").read_text())
    for name, evidence in spec["files"].items():
        if file_hash(directory / name) != evidence["sha256"]:
            raise ValueError("Pinned BFCL evaluator integrity check failed")
    return spec


def _unsupported(*_args, **_kwargs):
    raise ValueError("Only the Python matching path is enabled")


@lru_cache(maxsize=1)
def load_checker():
    upstream_provenance()
    constants = {}
    exec(compile((VENDOR / "enums.py").read_bytes(), str(VENDOR / "enums.py"), "exec"), constants)
    mappings = {}
    exec(
        compile(
            (VENDOR / "type_mappings.py").read_bytes(), str(VENDOR / "type_mappings.py"), "exec"
        ),
        mappings,
    )
    imports = {
        "re": re,
        "bfcl_eval.constants.enums": SimpleNamespace(Language=constants["Language"]),
        "bfcl_eval.constants.type_mappings": SimpleNamespace(**mappings),
        "bfcl_eval.constants.model_config": SimpleNamespace(
            MODEL_CONFIG_MAPPING={"project-prompted-json": SimpleNamespace(underscore_to_dot=False)}
        ),
        "bfcl_eval.eval_checker.ast_eval.type_convertor.java_type_converter": SimpleNamespace(
            java_type_converter=_unsupported
        ),
        "bfcl_eval.eval_checker.ast_eval.type_convertor.js_type_converter": SimpleNamespace(
            js_type_converter=_unsupported
        ),
    }

    def pinned_import(name, globals=None, locals=None, fromlist=(), level=0):
        if name not in imports or level:
            raise ImportError("BFCL checker requested an unreviewed dependency")
        return imports[name]

    namespace = {"__builtins__": {**vars(builtins), "__import__": pinned_import}}
    # Execute the exact hash-checked upstream bytes, not a rewritten matcher.
    exec(
        compile((VENDOR / "ast_checker.py").read_bytes(), str(VENDOR / "ast_checker.py"), "exec"),
        namespace,
    )
    return namespace["ast_checker"], constants["Language"].PYTHON


def score_output(item, output):
    if item["category"] not in CATEGORIES:
        raise ValueError("Unsupported evaluation category")
    try:
        calls = parse_output(output)
    except ValueError:
        return {
            "passed": False,
            "parseable": False,
            "has_call": None,
            "error_type": "output_format",
        }
    if item["category"] == "irrelevance":
        return {
            "passed": not calls,
            "parseable": True,
            "has_call": bool(calls),
            "error_type": None if not calls else "unexpected_call",
        }
    if not item.get("gold"):
        raise ValueError("Call-required category is missing gold")
    checker, language = load_checker()
    # Unexpected checker errors propagate as infrastructure failures, never a wrong answer.
    result = checker(
        item["tools"], calls, item["gold"], language, item["category"], "project-prompted-json"
    )
    return {
        "passed": bool(result["valid"]),
        "parseable": True,
        "has_call": bool(calls),
        "error_type": None if result["valid"] else result.get("error_type", "ast_mismatch"),
    }
