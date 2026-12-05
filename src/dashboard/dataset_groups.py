"""Publisher collections are a display grouping, never a new dataset identity."""

from collections import defaultdict


def publisher(row):
    repository = row["repository"]
    provider = "GitHub" if repository.startswith("github:") else "Hugging Face"
    owner = repository.removeprefix("github:").split("/")[0]
    # Keep providers distinct; a shared account name is not evidence of shared authorship.
    return provider, owner


def publisher_collections(snapshot):
    grouped = {}
    for row in snapshot.get("dataset_records", []):
        provider, owner = publisher(row)
        key = "publisher:" + provider.lower().replace(" ", "-") + ":" + owner.casefold()
        group = grouped.setdefault(
            key, {"group_id": key, "provider": provider, "owner": owner, "members": []}
        )
        group["members"].append(row)
    # Input order is already verified first, so collections preserve that priority.
    return list(grouped.values())


def find_collection(snapshot, selected):
    if not selected or not selected.startswith("publisher:"):
        return None
    return next((g for g in publisher_collections(snapshot) if g["group_id"] == selected), None)


def evidence_rank(row):
    if row.get("selected_file_count"):
        return 0 if row.get("structure_status") == "Structure validated" else 1
    preview = row.get("content_preview") or {}
    if preview.get("complete_scan") is True and preview.get("metrics"):
        return 2
    if preview.get("metrics"):
        return 3 if preview.get("status") == "sample_profiled" else 4
    return 5


def representatives(group):
    """One exact revision per repository, preferring reviewed/full evidence.

    Ties use the most recently observed metadata, then immutable identity. This is
    an evidence preference, not a claim about the order of upstream commit hashes.
    """
    repositories = defaultdict(list)
    for row in group["members"]:
        repositories[row["repository"]].append(row)
    chosen = []
    for rows in repositories.values():
        ordered = sorted(
            rows,
            key=lambda r: (
                r.get("last_seen_at") or "",
                r.get("source_modified_at") or "",
                r["entry_id"],
            ),
            reverse=True,
        )
        chosen.append(min(ordered, key=evidence_rank))
    return sorted(chosen, key=lambda r: (evidence_rank(r), r["repository"].casefold()))


def selection_ids(snapshot):
    return {r["entry_id"] for r in snapshot.get("dataset_records", [])} | {
        g["group_id"] for g in publisher_collections(snapshot)
    }
