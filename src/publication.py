"""Build a documented research-data release without republishing third-party corpora."""

import argparse
import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import zipfile
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import inspect, text

from src.config import PROJECT_ROOT
from src.db import Database
from src.evaluation.execution_bundle import digest, sha256
from src.evaluation.result_store import validate

PART_BYTES = 48 * 1024**2
PRIVATE = re.compile(
    r"(?<![\w:/])/(?:Users|scratch|sfs|home|var/folders|private/var)/[^\s\"<>]+"
    r"|postgres(?:ql)?(?:\+psycopg)?://[^\s\"]+"
)
TOKEN = re.compile(
    r"\b(?:hf_[A-Za-z0-9]{24,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}"
    r"|sb_secret_[A-Za-z0-9_-]{20,})\b"
)
SECRET_KEYS = {
    "password",
    "api_key",
    "access_token",
    "hf_token",
    "database_url",
    "dataset_database_url",
}
CASE_TABLES = {"evaluation_case_observations", "evaluation_case_memberships"}


def encoded(value):
    def default(item):
        return item.isoformat() if hasattr(item, "isoformat") else str(item)

    return json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
        default=default,
    ).encode()


def save(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2, default=str) + "\n")


def rows(path):
    with gzip.open(path, "rt") as stream:
        for line in stream:
            yield json.loads(line)


def public_value(value, counts, field=""):
    """Remove credentials/host paths; original document hashes remain source identifiers."""
    if isinstance(value, dict):
        result = {}
        for key, item in value.items():
            if key.lower() in SECRET_KEYS:
                counts["credential_fields_removed"] += 1
            elif key in {"description_reported", "title_reported"}:
                counts["publisher_prose_fields_omitted"] += 1
            else:
                result[key] = public_value(item, counts, key)
        return result
    if isinstance(value, list):
        return [public_value(item, counts, field) for item in value]
    if isinstance(value, str):
        if TOKEN.search(value):
            raise ValueError("Credential-like material found; inspect the private source locally")
        replaced, count = PRIVATE.subn("[private-location-removed]", value)
        counts["private_locations_removed"] += count
        return replaced
    return value


def safe_bytes(data):
    value = data.decode()
    if PRIVATE.search(value) or TOKEN.search(value):
        raise ValueError("Public release contains a private path, connection URI or token")


class ArchiveSet:
    """Independent ordinary ZIP parts; each JSON Lines member has a row count and digest."""

    def __init__(self, directory, family, limit=PART_BYTES):
        self.directory, self.family, self.limit = Path(directory), family, limit
        self.parts, self.members = [], []
        self.archive = self.path = None
        self.used = 0

    def finish(self):
        if self.archive is None:
            return
        self.archive.close()
        if self.path.stat().st_size >= 50 * 1024**2:
            raise ValueError("Release part is unexpectedly large for ordinary Git")
        self.parts.append(
            {
                "path": "archives/" + self.path.name,
                "bytes": self.path.stat().st_size,
                "sha256": sha256(self.path),
                "members": self.members,
            }
        )
        self.archive, self.path, self.members = None, None, []
        self.used = 0

    def open(self):
        if self.archive is None:
            self.directory.mkdir(parents=True, exist_ok=True)
            self.path = self.directory / f"{self.family}-{len(self.parts) + 1:03d}.zip"
            self.archive = zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED, compresslevel=6)

    def add(self, name, values):
        member = None
        count = part = 0
        h = None
        size = 0

        def close_member():
            if member is not None:
                member.close()
                self.members.append(
                    {
                        "table": name,
                        "name": member_name,
                        "rows": count,
                        "bytes": size,
                        "sha256": h.hexdigest(),
                    }
                )

        for value in values:
            data = encoded(value) + b"\n"
            safe_bytes(data)
            if len(data) > self.limit:
                raise ValueError("One research record exceeds the archive part budget")
            if self.used + len(data) > self.limit:
                close_member()
                member = None
                self.finish()
            if member is None:
                self.open()
                part += 1
                member_name = f"{name}-{part:03d}.jsonl"
                info = zipfile.ZipInfo(member_name, date_time=(2026, 1, 1, 0, 0, 0))
                info.compress_type = zipfile.ZIP_DEFLATED
                member = self.archive.open(info, "w")
                count, size, h = 0, 0, hashlib.sha256()
            member.write(data)
            count += 1
            size += len(data)
            self.used += len(data)
            h.update(data)
        close_member()


class StudyRelease:
    def __init__(self, cache, output=PROJECT_ROOT / "publishable-data"):
        self.cache, self.output = Path(cache), Path(output)
        self.redactions = Counter()

    def snapshot(self, target):
        """One consistent cached read; never fetch PostgreSQL case payloads."""
        if (self.cache / "database.json").exists():
            raise ValueError("Snapshot already exists; choose a new cache directory")
        self.cache.mkdir(parents=True, exist_ok=True)
        known = re.findall(
            r"^Table (core|public)\.(\w+) \{",
            (PROJECT_ROOT / "docs/database_schema.dbml").read_text(),
            re.M,
        )
        engine = Database(target, read_only=True).engine()
        inventory = {"captured_at": datetime.now(UTC).isoformat(), "tables": [], "omitted": []}
        try:
            with engine.connect().execution_options(isolation_level="REPEATABLE READ") as c:
                inspector = inspect(c)
                for schema, table in known:
                    if table in CASE_TABLES:
                        inventory["omitted"].append(
                            {
                                "table": f"{schema}.{table}",
                                "reason": "Reconstructed from verified local sealed collections to avoid bulk database egress",
                            }
                        )
                        continue
                    columns = inspector.get_columns(table, schema)
                    exported = [
                        column["name"]
                        for column in columns
                        if not (
                            schema == "core"
                            and table == "versions"
                            and column["name"] in {"title", "description"}
                        )
                    ]
                    projection = []
                    for column in exported:
                        if (
                            table in {"discovery_catalog_runs", "dataset_preview_runs"}
                            and column == "report"
                        ):
                            projection.append("(report::jsonb - 'records') AS report")
                        elif table == "discovery_catalog_entries" and column == "record":
                            projection.append(
                                "(record::jsonb - 'description_reported' - 'title_reported') AS record"
                            )
                        else:
                            projection.append('"' + column + '"')
                    primary = inspector.get_pk_constraint(table, schema).get(
                        "constrained_columns", []
                    )
                    order = (
                        " ORDER BY " + ",".join('"' + key + '"' for key in primary)
                        if primary
                        else ""
                    )
                    query = f'SELECT {",".join(projection)} FROM "{schema}"."{table}"{order}'
                    path = self.cache / f"{schema}.{table}.jsonl.gz"
                    count = 0
                    with gzip.open(path, "wb") as stream:
                        for row in (
                            c.execution_options(stream_results=True, yield_per=250)
                            .execute(text(query))
                            .mappings()
                        ):
                            stream.write(encoded(dict(row)) + b"\n")
                            count += 1
                    inventory["tables"].append(
                        {
                            "name": f"{schema}.{table}",
                            "file": path.name,
                            "rows": count,
                            "columns": [
                                {
                                    "name": col["name"],
                                    "type": str(col["type"]),
                                    "nullable": col["nullable"],
                                }
                                for col in columns
                                if col["name"] in exported
                            ],
                            "primary_key": primary,
                            "foreign_keys": inspector.get_foreign_keys(table, schema),
                            "sha256": sha256(path),
                        }
                    )
                    print(f"Cached {schema}.{table}: {count} rows", flush=True)
                inventory["stored_case_counts"] = dict(
                    c.execute(
                        text("""SELECT
                    (SELECT count(*) FROM evaluation_case_observations) AS observations,
                    (SELECT count(*) FROM evaluation_case_memberships) AS memberships""")
                    )
                    .mappings()
                    .one()
                )
        finally:
            engine.dispose()
        save(self.cache / "database.json", inventory)
        return inventory

    def build(self):
        if (self.output / "manifest.json").exists():
            raise ValueError(
                "A release already exists; preserve it and choose a new output directory"
            )
        self.output.mkdir(parents=True, exist_ok=True)
        database = json.loads((self.cache / "database.json").read_text())
        families = {}

        def archive(family):
            if family not in families:
                families[family] = ArchiveSet(self.output / "archives", family)
            return families[family]

        schema = []
        for table in database["tables"]:
            path = self.cache / table["file"]
            if sha256(path) != table["sha256"]:
                raise ValueError("Cached database export changed")
            name = table["name"]
            family = (
                "provenance"
                if "migration" in name or name.endswith("catalog_state")
                else "evaluations"
                if ".evaluation_" in name
                else "engineering"
                if ".model_pilot_" in name
                else "annotations"
                if name.startswith("core.")
                and any(s in name for s in ("capabilit", "review", "families"))
                else "measurements"
                if any(s in name for s in ("dataset_profile", "dataset_preview", "dataset_quality"))
                else "catalog"
            )
            archive(family).add(name, (public_value(row, self.redactions) for row in rows(path)))
            schema.append({k: v for k, v in table.items() if k not in {"file", "sha256"}})

        published = {
            r["collection_id"]: r
            for r in rows(self.cache / "public.evaluation_collections.jsonl.gz")
        }
        ledger = sqlite3.connect(self.cache / "assessment-ledger.sqlite")
        ledger.executescript("""DROP TABLE IF EXISTS assessments; DROP TABLE IF EXISTS memberships; DROP TABLE IF EXISTS items;
            CREATE TABLE assessments(sha TEXT PRIMARY KEY,payload TEXT NOT NULL);
            CREATE TABLE memberships(collection_id TEXT,model_key TEXT,sha TEXT,
                PRIMARY KEY(collection_id,model_key,sha));
            CREATE TABLE items(freeze_id TEXT,item_id TEXT,category TEXT,
                PRIMARY KEY(freeze_id,item_id));""")
        additional = []
        found = set()
        for path in sorted((PROJECT_ROOT / "data/processed/scored_results").glob("*/bundle.json")):
            bundle = json.loads(path.read_text())
            report, cases = validate(bundle)
            key = report["collection_id"]
            if key not in published:
                # Preserve validated earlier local results separately from the dashboard evidence.
                additional.append(
                    {
                        "collection_id": key,
                        "captured_cases": report["captured_cases"],
                        "expected_cases": report["expected_cases"],
                        "published_to_dashboard": False,
                        "source_sha256": sha256(path),
                    }
                )
                archive("supplementary").add(
                    "unpublished." + key, [public_value(bundle, self.redactions)]
                )
                continue
            if report != published[key]["report"]:
                raise ValueError("Local sealed report differs from the stored database report")
            found.add(key)
            observed = [row for row in cases if row["state"] != "unseen"]
            ledger.executemany(
                "INSERT OR IGNORE INTO assessments VALUES(?,?)",
                ((digest(row), encoded(row).decode()) for row in observed),
            )
            ledger.executemany(
                "INSERT INTO memberships VALUES(?,?,?)",
                ((key, row["model_key"], digest(row)) for row in observed),
            )
            ledger.executemany(
                "INSERT OR IGNORE INTO items VALUES(?,?,?)",
                ((report["freeze_id"], row["item_id"], row["category"]) for row in cases),
            )
            ledger.commit()
            print(
                f"Verified sealed collection {key[:12]}: {len(observed)} observations", flush=True
            )
        if found != set(published):
            raise ValueError(
                "A stored collection lacks its local sealed source; release is incomplete"
            )
        counts = {
            name: ledger.execute(f"SELECT count(*) FROM {name}").fetchone()[0]
            for name in ("assessments", "memberships", "items")
        }
        if (
            counts["assessments"] != database["stored_case_counts"]["observations"]
            or counts["memberships"] != database["stored_case_counts"]["memberships"]
        ):
            raise ValueError("Local assessments do not reconcile with the hosted database")
        archive("assessments").add(
            "case_assessments",
            (
                {"assessment_sha256": sha, **json.loads(payload)}
                for sha, payload in ledger.execute(
                    "SELECT sha,payload FROM assessments ORDER BY sha"
                )
            ),
        )
        archive("memberships").add(
            "collection_case_memberships",
            (
                {"collection_id": cid, "model_key": model, "assessment_sha256": sha}
                for cid, model, sha in ledger.execute(
                    "SELECT * FROM memberships ORDER BY collection_id,model_key,sha"
                )
            ),
        )
        archive("evaluations").add(
            "evaluation_items",
            (
                dict(zip(("freeze_id", "item_id", "category"), row, strict=True))
                for row in ledger.execute("SELECT * FROM items ORDER BY freeze_id,item_id")
            ),
        )
        ledger.close()
        (self.cache / "assessment-ledger.sqlite").unlink()

        local_reports = []
        for root in (
            "dataset_profiles",
            "dataset_previews",
            "dataset_full_profiles",
            "dataset_quality",
            "dataset_reports",
        ):
            patterns = ("*/summary.json",) if root == "dataset_reports" else ("*/report.json",)
            for pattern in patterns:
                for path in sorted((PROJECT_ROOT / "data/processed" / root).glob(pattern)):
                    data = json.loads(path.read_text())
                    if not isinstance(data, dict) or not (
                        "run_id" in data or "generated_at" in data
                    ):
                        continue
                    archive("detailed-reports").add(
                        f"{root}.{path.parent.name}",
                        [
                            {
                                "source_sha256": sha256(path),
                                "document": public_value(data, self.redactions),
                            }
                        ],
                    )
                    local_reports.append(
                        {"kind": root, "run": path.parent.name, "source_sha256": sha256(path)}
                    )
        for path in sorted((PROJECT_ROOT / "config").glob("*.json")):
            data = public_value(json.loads(path.read_text()), self.redactions)
            archive("provenance").add("configuration." + path.stem, [data])
        archive("provenance").add("additional_local_collections", additional)
        diagnostic_sources, unique_diagnostics = [], set()
        root = PROJECT_ROOT / "data/processed/dataset_profiles"
        for path in sorted(root.rglob("*.jsonl")):
            if path.name not in {"row_index.jsonl", "issues.jsonl"}:
                continue
            identity = sha256(path)
            diagnostic_sources.append(
                {
                    "artifact": path.relative_to(PROJECT_ROOT).as_posix(),
                    "sha256": identity,
                    "bytes": path.stat().st_size,
                }
            )
            if identity in unique_diagnostics or path.stat().st_size == 0:
                continue
            unique_diagnostics.add(identity)

            def diagnostic_rows(source=path):
                with source.open() as stream:
                    for line in stream:
                        yield public_value(json.loads(line), self.redactions)

            archive("row-diagnostics").add(path.stem + "." + identity, diagnostic_rows())
        archive("provenance").add("row_diagnostic_sources", diagnostic_sources)
        documents = [
            PROJECT_ROOT / "data/processed" / name
            for name in (
                "hf_model_catalog_latest.json",
                "known_hf_models.json",
                "new_hf_models.json",
                "hf_model_discovery_summary.json",
                "hf_model_discovery_attempt_latest.json",
                "model_reviews/model_candidate_reviews.json",
                "model_reviews/review_summary.json",
            )
        ]
        local_metadata, seen_metadata = [], set()
        for path in documents:
            if not path.is_file():
                continue
            identity = sha256(path)
            local_metadata.append(
                {"artifact": path.relative_to(PROJECT_ROOT).as_posix(), "sha256": identity}
            )
            if identity not in seen_metadata:
                seen_metadata.add(identity)
                archive("exploration-history").add(
                    "document." + identity,
                    [public_value(json.loads(path.read_text()), self.redactions)],
                )
        archive("provenance").add("local_exploration_sources", local_metadata)
        repositories = {
            row["repository_id"]: row for row in rows(self.cache / "core.repositories.jsonl.gz")
        }
        licenses = {}
        for row in rows(self.cache / "core.version_licenses.jsonl.gz"):
            licenses.setdefault(row["version_id"], []).append(row["license_id"])
        archive("catalog").add(
            "source_attribution",
            (
                {
                    "version_id": row["version_id"],
                    "kind": repositories[row["repository_id"]]["kind"],
                    "repository": repositories[row["repository_id"]]["repository"],
                    "revision": row["revision"],
                    "source_url": row.get("source_url"),
                    "declared_licenses": licenses.get(row["version_id"], []),
                    "upstream_content_redistributed": False,
                }
                for row in rows(self.cache / "core.versions.jsonl.gz")
            ),
        )
        material_inventory = []
        restricted = self.output / "restricted"
        for area in ("raw", "processed"):
            for folder in sorted((PROJECT_ROOT / "data" / area).iterdir()):
                files = (
                    [folder]
                    if folder.is_file()
                    else [p for p in folder.rglob("*") if p.is_file() and not p.is_symlink()]
                )
                material_inventory.append(
                    {
                        "location": f"data/{area}/{folder.name}",
                        "files": len(files),
                        "bytes": sum(p.stat().st_size for p in files),
                        "disposition": "scientific records represented in release where validated; original artifacts retained locally",
                        "not_bulk_redistributed": "Raw benchmark content, prediction text, temporary caches, prepared bundles and private logs have distinct source terms or are working artifacts.",
                    }
                )
        retained = []
        for path in sorted((PROJECT_ROOT / "data/raw").rglob("*")):
            if (
                not path.is_file()
                or path.is_symlink()
                or not path.name.endswith((".tar.gz", ".zip"))
            ):
                continue
            relative = path.relative_to(PROJECT_ROOT / "data/raw")
            destination = restricted / "raw-archives" / relative
            destination.parent.mkdir(parents=True, exist_ok=True)
            if not destination.exists():
                os.link(path, destination)
            retained.append(
                {
                    "path": "raw-archives/" + relative.as_posix(),
                    "bytes": path.stat().st_size,
                    "sha256": sha256(path),
                    "publicly_released": False,
                }
            )
        save(restricted / "inventory.json", retained)
        (restricted / "README.local.txt").write_text(
            "LOCAL ONLY. Git ignores this directory. These are hard links to original raw archives, "
            "not independently frozen copies. They may contain publisher examples, generated response text "
            "or private operational paths. Do not upload this directory without a source-by-source review.\n"
        )
        save(
            self.output / "excluded-materials.json",
            {
                "source_directories": material_inventory,
                "locally_linked_raw_archives": len(retained),
                "raw_archives_released": False,
                "project_generated_raw_predictions": "Present in local returned journals; not included in the public assessment-level release pending content/terms review.",
            },
        )
        for group in families.values():
            group.finish()
        archives = [part for group in families.values() for part in group.parts]
        manifest = {
            "schema": "agent-study-data-release-v1",
            "released_on": datetime.now(UTC).isoformat(),
            "database_snapshot_at": database["captured_at"],
            "source_code_commit": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], cwd=PROJECT_ROOT, text=True
            ).strip(),
            "builder_sha256": sha256(Path(__file__)),
            "project_data_license": "CC-BY-4.0",
            "published_collections": len(published),
            **counts,
            "additional_local_collections": additional,
            "database_tables": schema,
            "detailed_local_reports": local_reports,
            "redactions": dict(self.redactions),
            "archives": archives,
            "scope": "All project database research/control tables except bulk cases reconstructed from sealed local evidence; additional validated local collections and available detailed reports are separate.",
            "limitations": [
                "Source benchmark examples, answers, model weights, tokenizer assets, raw prediction text and private operational logs are not redistributed.",
                "Publisher prose is omitted; factual source metadata retain upstream attribution and terms.",
                "Original report identifiers refer to source documents; released projections/redactions have their own archive/member checksums.",
                "Complete detailed artifacts for remote-only profiling/audit runs may exist only in GitHub Actions; all stored database evidence is included.",
                "Collections overlap; membership counts are not independent model evaluations.",
            ],
        }
        save(self.output / "manifest.json", manifest)
        save(
            self.output / "schema.json",
            {
                "database_relations": schema,
                "release_relations": {
                    "case_assessments": "assessment_sha256 plus the 16 original assessed-case fields; hash covers original fields only",
                    "collection_case_memberships": "collection_id + model_key -> model result; assessment_sha256 -> case assessment",
                    "evaluation_items": "freeze_id + item_id identifies a planned item; includes unseen items",
                },
            },
        )
        (self.output / "SHA256SUMS").write_text(
            "".join(f"{part['sha256']}  {part['path']}\n" for part in archives)
        )
        return manifest


def verify(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    counts = Counter()
    for part in manifest["archives"]:
        path = directory / part["path"]
        if sha256(path) != part["sha256"]:
            raise ValueError("Archive checksum mismatch")
        with zipfile.ZipFile(path) as archive:
            if set(archive.namelist()) != {member["name"] for member in part["members"]}:
                raise ValueError("Archive inventory mismatch")
            for member in part["members"]:
                h, count, size = hashlib.sha256(), 0, 0
                with archive.open(member["name"]) as stream:
                    for line in stream:
                        safe_bytes(line)
                        value = json.loads(line)
                        if member["table"] == "case_assessments":
                            if (
                                digest({k: v for k, v in value.items() if k != "assessment_sha256"})
                                != value["assessment_sha256"]
                            ):
                                raise ValueError("Assessment identity mismatch")
                        h.update(line)
                        count += 1
                        size += len(line)
                if (h.hexdigest(), count, size) != (
                    member["sha256"],
                    member["rows"],
                    member["bytes"],
                ):
                    raise ValueError("Member reconciliation failed")
                counts[member["table"]] += count
    if (
        counts["case_assessments"] != manifest["assessments"]
        or counts["collection_case_memberships"] != manifest["memberships"]
    ):
        raise ValueError("Release counts disagree")
    return {
        "status": "verified",
        "archives": len(manifest["archives"]),
        "assessments": manifest["assessments"],
        "memberships": manifest["memberships"],
        "archive_bytes": sum(part["bytes"] for part in manifest["archives"]),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("snapshot", "build", "verify"))
    parser.add_argument("--cache", type=Path, default=PROJECT_ROOT / ".cache/publication/database")
    parser.add_argument("--output", type=Path, default=PROJECT_ROOT / "publishable-data")
    parser.add_argument("--target", choices=("hosted", "local-compose"), default="hosted")
    args = parser.parse_args()
    release = StudyRelease(args.cache, args.output)
    if args.action == "snapshot":
        value = release.snapshot(args.target)
        print(json.dumps({"snapshot_at": value["captured_at"], "tables": len(value["tables"])}))
    elif args.action == "build":
        value = release.build()
        print(
            json.dumps(
                {
                    "collections": value["published_collections"],
                    "assessments": value["assessments"],
                    "archives": len(value["archives"]),
                }
            )
        )
    else:
        print(json.dumps(verify(args.output)))


if __name__ == "__main__":
    main()
