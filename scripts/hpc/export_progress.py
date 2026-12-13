"""Snapshot finalized journals during active jobs; collect with the frozen local scorers."""

import argparse
import hashlib
import io
import json
import re
import shutil
import tarfile
import time
from datetime import UTC, datetime
from pathlib import Path

OUTCOMES = {"completed", "truncated", "timeout"}


def digest(value):
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, ensure_ascii=False, allow_nan=False).encode()
    ).hexdigest()


def checksum(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    if path.is_symlink():
        raise ValueError(f"Unsafe journal file: {path}")
    with path.open("rb") as stream:
        data = stream.read(8 * 1024**2 + 1)
    if len(data) > 8 * 1024**2:
        raise ValueError(f"Unsafe journal file: {path}")
    return data, json.loads(data)


def binding(path):
    data, value = read(path)
    if digest(value["binding"]) != value["binding_sha256"]:
        raise ValueError(f"Invalid binding: {path}")
    return data, value["binding_sha256"]


def finalized(result, ids, full, missing_records=None):
    """Read each atomic record once. Terminal records are never retried by workers."""
    captured = []
    skipped = 0
    for path in sorted((result / "cases").glob("*.json")):
        for attempt in range(3):
            try:
                data, record = read(path)
                break
            except FileNotFoundError:
                if attempt < 2:
                    time.sleep(0.05)
        else:
            # Directory listings on shared scratch can outlive file visibility.
            # Absence is missing evidence, never a successful or failed outcome.
            skipped += 1
            if missing_records is not None:
                missing_records.append(str(path))
            continue
        if (
            digest({k: v for k, v in record.items() if k != "record_sha256"})
            != record["record_sha256"]
            or record["id"] not in ids
            or path.stem != digest(record["id"])
            or not 1 <= len(record["attempts"]) <= 3
            or any(a["state"] != "infrastructure_failure" for a in record["attempts"][:-1])
        ):
            raise ValueError(f"Invalid journal record: {path}")
        if record["attempts"][-1]["state"] not in OUTCOMES:
            skipped += 1
            continue
        captured.append(("cases/" + path.name, data, record))
    if not captured:
        return [], 0, skipped
    metadata = []
    hashes = {}
    for name in ("request.json", "runtime.json", *(["runtime_gate.json"] if full else [])):
        data, hashes[name] = binding(result / name)
        metadata.append((name, data))
    for _, _, record in captured:
        if record["request_sha256"] != hashes["request.json"] or any(
            a["runtime_sha256"] != hashes["runtime.json"] for a in record["attempts"]
        ):
            raise ValueError(f"Case provenance mismatch: {result}")
    return metadata + [(name, data) for name, data, _ in captured], len(captured), skipped


def chunks(root, manifest):
    if "chunk_keys" in manifest:
        for key in manifest["chunk_keys"]:
            part = json.loads((root / "datasets" / key / "manifest.json").read_text())
            yield key, [m["key"] for m in part["models"]], set(part["selected_ids"])
    else:
        for track, definition in manifest["tracks"].items():
            items = [json.loads(line) for line in (root / "tracks" / track / "items.jsonl").open()]
            size = manifest["chunk_size"]
            for index in range(definition["chunks"]):
                ids = {v["id"] for v in items[index * size : (index + 1) * size]}
                yield f"{track}/chunk-{index:05d}", definition["model_keys"], ids


def archive_chunk(path, entries):
    if (
        len(entries) > 9000
        or sum(len(data) for _, data in entries) > 240 * 1024**2
        or any(len(data) > 8 * 1024**2 for _, data in entries)
    ):
        raise ValueError("Chunk exceeds collector limits")
    temporary = path.with_suffix(".partial")
    with tarfile.open(temporary, "w:gz") as stream:
        for name, data in entries:
            info = tarfile.TarInfo(name)
            info.size = len(data)
            info.mode = 0o600
            stream.addfile(info, io.BytesIO(data))
    if temporary.stat().st_size > 128 * 1024**2:
        raise ValueError("Compressed chunk exceeds collector limit")
    temporary.replace(path)
    value = checksum(path)
    path.with_name(path.name + ".sha256").write_text(f"{value}  {path.name}\n")
    return value


def resumed_count(archive, chunk, models, ids, full):
    """Reuse only checksum-verified archives from this interrupted snapshot."""
    sidecar = archive.with_name(archive.name + ".sha256")
    expected = sidecar.read_text().split()[0]
    if checksum(archive) != expected:
        raise ValueError(f"Existing snapshot checksum mismatch: {archive}")
    if archive.stat().st_size > 128 * 1024**2:
        raise ValueError("Existing archive exceeds collector limits")
    names = set()
    size = count = 0
    case_names = {digest(value) + ".json" for value in ids}
    metadata = {"request.json", "runtime.json"} | ({"runtime_gate.json"} if full else set())
    seen_models = set()
    with tarfile.open(archive, "r:gz") as stream:
        for member in stream:
            parts = member.name.split("/")
            size += member.size
            if (
                not member.isfile()
                or member.name in names
                or len(parts) not in (3, 4)
                or parts[1] not in models
                or member.size > 8 * 1024**2
                or size > 240 * 1024**2
                or len(names) >= 9000
                or parts[0] != chunk
            ):
                raise ValueError("Invalid existing snapshot archive")
            if len(parts) == 4:
                if parts[2] != "cases" or parts[3] not in case_names:
                    raise ValueError("Unexpected existing case identity")
                seen_models.add((parts[0], parts[1]))
                count += 1
            elif parts[2] not in metadata:
                raise ValueError("Unexpected existing archive metadata")
            names.add(member.name)
    for chunk, model in seen_models:
        if any(f"{chunk}/{model}/{name}" not in names for name in metadata):
            raise ValueError("Existing cases lack runtime provenance")
    return count, expected


def snapshot_suite(root, output, destination, resume=False):
    manifest = json.loads((root / "suite.json").read_text())
    suite_id = manifest["suite_sha256"]
    if (
        not re.fullmatch(r"[0-9a-f]{64}", suite_id)
        or digest({k: v for k, v in manifest.items() if k != "suite_sha256"}) != suite_id
        or (root / "SUITE_ID").read_text().strip() != suite_id
    ):
        raise ValueError("Frozen suite identity mismatch")
    for name, expected in manifest["files"].items():
        relative = Path(name)
        if (
            relative.is_absolute()
            or ".." in relative.parts
            or checksum(root / relative) != expected
        ):
            raise ValueError(f"Frozen input changed: {name}")
    destination.mkdir(exist_ok=resume)
    full = "chunk_keys" in manifest
    receipts = []
    captured = skipped = 0
    expected_cases = 0
    missing_records = []
    reused = 0
    for key, models, ids in chunks(root, manifest):
        track, chunk = key.split("/")
        if not re.fullmatch(r"[a-z][a-z0-9_]*", track) or not re.fullmatch(r"chunk-\d+", chunk):
            raise ValueError("Invalid chunk identity")
        expected_cases += len(models) * len(ids)
        filename = f"{'suite-' if full else ''}{track}-{chunk}-{suite_id}.tar.gz"
        archive = destination / filename
        identity = {"dataset_chunk": key} if full else {"track": track, "chunk": int(chunk[6:])}
        if resume and archive.exists():
            count, value = resumed_count(archive, chunk, models, ids, full)
            captured += count
            reused += 1
            receipts.append({**identity, "archive": filename, "sha256": value})
            continue
        entries = []
        for model in models:
            if not re.fullmatch(r"[a-z][a-z0-9_]*", model):
                raise ValueError("Invalid model identity")
            result = output / suite_id / key / model
            files, count, pending = finalized(result, ids, full, missing_records)
            entries.extend((f"{chunk}/{model}/{name}", data) for name, data in files)
            captured += count
            skipped += pending
        if not entries:
            continue
        value = archive_chunk(archive, entries)
        receipts.append({**identity, "archive": filename, "sha256": value})
    (destination / "exports.json").write_text(
        json.dumps({"suite_sha256": suite_id, "archives": receipts}, indent=2) + "\n"
    )
    return {
        "suite_sha256": suite_id,
        "archives": len(receipts),
        "captured_outcomes": captured,
        "expected_extension_cases": expected_cases,
        "unfinished_records_skipped": skipped,
        "unavailable_records_skipped": len(missing_records),
        "unavailable_record_paths": missing_records,
        "reused_archives": reused,
        "skipped_counts_scope": "newly scanned records; reused archives were not refreshed",
        "extension_complete": captured == expected_cases,
    }


def export(home, scratch, targets, resume_latest=False):
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%S%fZ")
    destination = home / f"evaluation-progress-{stamp}"
    if resume_latest:
        candidates = sorted(p for p in home.glob("evaluation-progress-*") if p.is_dir())
        if not candidates:
            raise ValueError("No earlier progress folder to resume; omit --resume-latest")
        destination = candidates[-1]
        if destination.with_suffix(".tar.gz.sha256").exists():
            raise ValueError(
                "Latest snapshot is already packaged; omit --resume-latest for fresh data"
            )
        print(f"Resuming {destination}", flush=True)
    else:
        destination.mkdir()
    report = {"created_at": stamp, "scores_published": False, "experiments": {}}
    report["resumed"] = resume_latest
    for target in targets:
        root = home / target["upload"]
        identifier = target["id"]
        if not (root / "SUITE_ID").exists():
            print(f"{identifier}: upload not present; skipped", flush=True)
            continue
        if (root / "SUITE_ID").read_text().strip() != target["suite_sha256"]:
            raise ValueError(f"Unexpected frozen upload: {identifier}")
        print(f"Snapshotting {identifier} finalized records...", flush=True)
        result = snapshot_suite(
            root, scratch / target["scratch"], destination / identifier, resume=resume_latest
        )
        report["experiments"][identifier] = result
        report_path = destination / "snapshot.json"
        temporary = report_path.with_suffix(".partial")
        temporary.write_text(json.dumps(report, indent=2) + "\n")
        temporary.replace(report_path)
        print(json.dumps({"experiment": identifier, **result}), flush=True)
    (destination / "snapshot.json").write_text(json.dumps(report, indent=2) + "\n")
    archive = destination.with_suffix(".tar.gz")
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(destination, arcname=destination.name)
    archive.with_name(archive.name + ".sha256").write_text(f"{checksum(archive)}  {archive.name}\n")
    print(f"Download both:\n{archive}\n{archive}.sha256", flush=True)


def collect(directory):
    """No database writes: delegate scoring to the existing pinned collectors."""
    from src.evaluation.experiment import Experiments

    registry = Experiments()
    report = json.loads((directory / "snapshot.json").read_text())
    planned = []
    for identifier, summary in report["experiments"].items():
        _, manifest = registry.workspace(registry.get(identifier))
        if manifest["suite_sha256"] != summary["suite_sha256"]:
            raise ValueError("Downloaded suite differs from local prepared experiment")
        folder = directory / identifier
        receipts = json.loads((folder / "exports.json").read_text())
        if receipts["suite_sha256"] != manifest["suite_sha256"]:
            raise ValueError("Export identity mismatch")
        tracks = set()
        for row in receipts["archives"]:
            name = row["archive"]
            if Path(name).name != name or checksum(folder / name) != row["sha256"]:
                raise ValueError("Returned archive checksum mismatch")
            sidecar = (folder / (name + ".sha256")).read_text().split()[0]
            if sidecar != row["sha256"]:
                raise ValueError("Returned checksum sidecar mismatch")
            tracks.add(row.get("track") or row["dataset_chunk"].split("/")[0])
        if tracks:
            planned.append((identifier, folder, sorted(tracks)))
    for identifier, folder, tracks in planned:
        print(f"Validating and scoring {identifier}: {', '.join(tracks)}", flush=True)
        registry.collect(
            identifier,
            folder,
            tracks=tracks,
            reuse_returns=registry.root / "data/raw/hpc_returns",
        )
    print(
        "Scoring finished. Existing dashboard/database unchanged; inspect coverage before publishing."
    )


def package(output):
    from src.evaluation.experiment import Experiments

    registry = Experiments()
    targets = json.loads((registry.root / "config/hpc_returns.json").read_text())
    folder = output / "export-progress"
    folder.mkdir(parents=True, exist_ok=True)
    for row in targets:
        _, manifest = registry.workspace(registry.get(row["id"]))
        row["suite_sha256"] = manifest["suite_sha256"]
    (folder / "targets.json").write_text(json.dumps(targets, indent=2) + "\n")
    for filename in ("export_progress.py", "export_progress.sh"):
        shutil.copy2(Path(__file__).with_name(filename), folder / filename)
    archive = output / "export-progress-upload.tar.gz"
    with tarfile.open(archive, "w:gz") as stream:
        stream.add(folder, arcname=folder.name)
    archive.with_name(archive.name + ".sha256").write_text(f"{checksum(archive)}  {archive.name}\n")
    print(archive)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    command = commands.add_parser("export")
    command.add_argument("--home", type=Path, required=True)
    command.add_argument("--scratch", type=Path, required=True)
    command.add_argument("--targets", type=Path, required=True)
    command.add_argument("--resume-latest", action="store_true")
    command = commands.add_parser("collect")
    command.add_argument("directory", type=Path)
    command = commands.add_parser("package")
    command.add_argument("--output", type=Path, default=Path("data/processed/hpc_progress"))
    args = parser.parse_args()
    if args.action == "export":
        export(args.home, args.scratch, json.loads(args.targets.read_text()), args.resume_latest)
    elif args.action == "collect":
        collect(args.directory.resolve())
    else:
        package(args.output)


if __name__ == "__main__":
    main()
