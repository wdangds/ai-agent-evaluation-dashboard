"""Remove disposable files and deduplicate immutable, completed profile indexes.

Preview by default; --apply executes the displayed allowlist. Frozen evaluation
bundles, answer keys, raw source caches and virtual environments are never scanned.
"""

import argparse
import filecmp
import hashlib
import json
import os
import shutil
import tempfile
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def disposable(root):
    paths = [root / name for name in (".pytest_cache", ".ruff_cache", "__pycache__")]
    for name in ("src", "tests", "scripts"):
        paths.extend((root / name).rglob("__pycache__"))
    # Only the obsolete downloader demonstration; no evaluation model weights.
    paths.append(root / "model_store/sshleifer/tiny-gpt2")
    return sorted({p for p in paths if p.is_dir() and not p.is_symlink()})


def duplicate_indexes(root):
    grouped = defaultdict(list)
    directory = root / "data/processed/dataset_profiles"
    for report in sorted(directory.glob("*/report.json"), reverse=True):
        if report.is_symlink() or report.parent.is_symlink():
            continue
        value = json.loads(report.read_text())
        if value.get("status") not in {"completed", "completed_with_findings"}:
            continue
        for path in sorted(report.parent.glob("*/row_index.jsonl")):
            if path.is_symlink() or path.parent.is_symlink() or path.stat().st_size < 1024**2:
                continue
            grouped[(path.stat().st_size, checksum(path))].append(path)
    pairs = []
    for paths in grouped.values():
        source = paths[0]  # Most recent completed run, retaining every original path.
        for target in paths[1:]:
            if not source.samefile(target):
                pairs.append((source, target))
    return pairs


def consolidate(source, target):
    """Replace only a byte-identical sealed index, atomically on one filesystem."""
    if source.stat().st_dev != target.stat().st_dev:
        raise ValueError("Index copies must be on the same filesystem")
    if not filecmp.cmp(source, target, shallow=False):
        raise ValueError("Index contents changed after planning")
    descriptor, temporary = tempfile.mkstemp(prefix=".deduplicate-", dir=target.parent)
    os.close(descriptor)
    temporary = Path(temporary)
    try:
        temporary.unlink()
        os.link(source, temporary)
        os.replace(temporary, target)
    finally:
        temporary.unlink(missing_ok=True)


def clean(root=ROOT, *, apply=False):
    remove, pairs = disposable(root), duplicate_indexes(root)
    result = {
        "mode": "apply" if apply else "preview",
        "remove": [str(p.relative_to(root)) for p in remove],
        "consolidate": [
            {"keep": str(a.relative_to(root)), "replace": str(b.relative_to(root))}
            for a, b in pairs
        ],
        "duplicate_index_bytes": sum(b.stat().st_size for _, b in pairs),
    }
    if apply:
        for source, target in pairs:
            consolidate(source, target)
        for path in remove:
            shutil.rmtree(path)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    print(json.dumps(clean(apply=args.apply), indent=2))
