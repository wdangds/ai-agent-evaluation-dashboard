"""Readable display names, independent of immutable artifact and experiment identities."""

import json
from collections import defaultdict
from functools import lru_cache

from src.config import PROJECT_ROOT

DATASET_NAMES = {
    row["repository"]: row.get("display_name", row["name"])
    for row in json.loads((PROJECT_ROOT / "config/dashboard_sources.json").read_text())
    if row.get("repository")
}


def canonical_dataset_names():
    return {
        row["canonical_id"]: row.get("display_name", row["canonical_id"])
        for row in json.loads((PROJECT_ROOT / "config/dataset_bundle.json").read_text())["sources"]
    }


class DisplayNames:
    def __init__(self, records):
        records = list(records)
        versions, owners = defaultdict(set), defaultdict(set)
        for row in records:
            kind, repo = row["kind"], row["repository"]
            versions[(kind, repo)].add(row["revision"])
            owners[(kind, self.base(row))].add(repo)
        self.labels = {}
        for row in records:
            kind, repo, revision = row["kind"], row["repository"], row["revision"]
            name = self.base(row)
            if len(owners[(kind, name)]) > 1:
                name += " · " + repo
            revisions = sorted(versions[(kind, repo)])
            if len(revisions) > 1:
                name += f" · snapshot {revisions.index(revision) + 1}"
            self.labels[(kind, repo, revision)] = name

    @staticmethod
    def base(row):
        return (
            (DATASET_NAMES.get(row["repository"]) if row["kind"] == "dataset" else None)
            or row.get("title_reported")
            or row["repository"].rsplit("/", 1)[-1]
        )

    def artifact(self, kind, repository, revision):
        return self.labels.get((kind, repository, revision), repository.rsplit("/", 1)[-1])


def names_for(snapshot):
    records = {
        (r["kind"], r["repository"], r["revision"]): r
        for r in snapshot.get("records", []) + snapshot.get("dataset_records", [])
    }
    # Reviewed file snapshots use a coverage summary object, not scored edges.
    edges = [
        edge
        for key in ("coverage", "dataset_coverage")
        for edge in (snapshot.get(key) if isinstance(snapshot.get(key), list) else [])
    ]
    for edge in edges:
        for kind in ("model", "dataset"):
            repository, revision = edge[f"{kind}_id"], edge[f"{kind}_revision"]
            records.setdefault(
                (kind, repository, revision),
                {"kind": kind, "repository": repository, "revision": revision},
            )
    return DisplayNames(records.values())


@lru_cache(maxsize=1)
def experiment_aliases():
    """Display-only names; frozen IDs still own scoring and comparison semantics."""
    path = PROJECT_ROOT / "config/experiments.json"
    if not path.is_file():
        return {}
    return {
        panel: row["id"].replace("experiment-", "Experiment ")
        for row in json.loads(path.read_text())["experiments"]
        for panel in row.get("panels", [])
    }


class ExperimentNames:
    def __init__(self, edges):
        experiments = defaultdict(set)
        for row in edges:
            experiments[(row["dataset_id"], row["dataset_revision"])].add(
                (row["freeze_id"], row["protocol_id"])
            )
        self.experiments = {key: sorted(values) for key, values in experiments.items()}

    def suffix(self, row):
        alias = experiment_aliases().get(row["freeze_id"])
        if alias:
            return " · " + alias
        experiments = self.experiments.get((row["dataset_id"], row["dataset_revision"]), [])
        key = (row["freeze_id"], row["protocol_id"])
        return (
            f" · unregistered experiment {experiments.index(key) + 1}"
            if len(experiments) > 1 and key in experiments
            else ""
        )
