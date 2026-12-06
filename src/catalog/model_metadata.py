"""Small exact-version model metadata overlays; never grant evaluation eligibility."""

import json
import re
from copy import deepcopy
from functools import lru_cache

from src.config import PROJECT_ROOT
from src.models.review import map_family

PATH = PROJECT_ROOT / "config/model_metadata_reviews.json"
RULES = PROJECT_ROOT / "config/model_family_rules.json"


class ModelMetadata:
    """Reviewed declarations fill gaps without replacing measured or curated values."""

    def __init__(self, document):
        if document.get("schema") != "model-metadata-reviews-v1":
            raise ValueError("Unsupported model metadata review schema")
        self.records = {}
        for row in document["records"]:
            key = (row["model_id"], row["revision"])
            count = row.get("parameter_count_reported")
            if (
                key in self.records
                or not re.fullmatch(r"[0-9a-f]{40}", key[1])
                or row.get("scope") != "metadata_only"
                or (count is not None and (type(count) is not int or count <= 0))
                or not isinstance(row.get("rationale"), str)
                or not row["rationale"].strip()
                or not any(
                    f"/{key[0]}/revision/{key[1]}" in e["url"]
                    or f"/{key[0]}/resolve/{key[1]}/" in e["url"]
                    for e in row.get("evidence", [])
                )
                or any(not e["url"].startswith("https://") for e in row.get("evidence", []))
                or set(row)
                - {
                    "model_id",
                    "revision",
                    "scope",
                    "family_group",
                    "family_mapping_status",
                    "parameter_count_reported",
                    "license_reported",
                    "declared_parents",
                    "rationale",
                    "evidence",
                    "reviewed_on",
                    "field_reviews",
                    "parameter_count_source",
                }
            ):
                raise ValueError("Invalid model metadata review")
            fields = row.get("field_reviews", {})
            if (
                not isinstance(fields, dict)
                or set(fields) - {"family", "parameters", "license"}
                or any(
                    not isinstance(v, dict) or not v.get("status") or not v.get("reason")
                    for v in fields.values()
                )
            ):
                raise ValueError("Invalid model metadata field review")
            if any(
                row.get(k) for k in ("family_group", "parameter_count_reported", "license_reported")
            ) and not row.get("evidence"):
                raise ValueError("Model metadata values require source evidence")
            self.records[key] = row

    def fill(self, record):
        result = deepcopy(record)
        review = self.records.get((record["repository"], record["revision"]))
        if review:
            result["metadata_review"] = deepcopy(review)
            for field in ("parameter_count_reported", "license_reported", "declared_parents"):
                if not result.get(field) and review.get(field):
                    result[field] = deepcopy(review[field])
            if result.get("family_group") in {None, "", "Unreviewed"} and review.get(
                "family_group"
            ):
                result["family_group"] = review["family_group"]
                result["family_mapping_status"] = review.get("family_mapping_status")
            if not record.get("parameter_count_reported") and review.get(
                "parameter_count_reported"
            ):
                result["parameter_count_source"] = review.get("parameter_count_source")
        return result


@lru_cache(maxsize=1)
def model_metadata():
    document = (
        json.loads(PATH.read_text())
        if PATH.exists()
        else {"schema": "model-metadata-reviews-v1", "records": []}
    )
    return ModelMetadata(document)


def enrich_models(records):
    """Reuse publisher anchors and declared parent graphs on every weekly refresh."""
    enriched = [model_metadata().fill(r) if r["kind"] == "model" else deepcopy(r) for r in records]
    nodes = {}
    # Reviewed ancestor pins establish broad families, never a historical parent
    # revision, inherited parameter count or inherited license. Conflicting
    # version declarations are unioned rather than resolved by iteration order.
    for row in [
        *[{"repository": r["model_id"], **r} for r in model_metadata().records.values()],
        *[r for r in enriched if r["kind"] == "model"],
    ]:
        node = nodes.setdefault(row["repository"], {"parents": []})
        node["parents"] = sorted(set(node["parents"]) | set(row.get("declared_parents") or []))
        if row.get("family_group") not in {None, "", "Unreviewed"}:
            node.setdefault("reviewed_families", set()).add(row["family_group"])
    for node in nodes.values():
        if len(node.get("reviewed_families", set())) == 1:
            node["override"] = {"family_group": next(iter(node["reviewed_families"]))}
    for record in enriched:
        for parent in record.get("declared_parents") or []:
            nodes.setdefault(parent, {"parents": []})
    anchors = json.loads(RULES.read_text())["anchors"]
    for row in enriched:
        if row["kind"] != "model" or row.get("family_group") not in {None, "", "Unreviewed"}:
            continue
        mapping = map_family(
            row["repository"],
            {**nodes, row["repository"]: {"parents": row.get("declared_parents") or []}},
            anchors,
        )
        row["family_mapping_status"] = mapping["status"]
        if mapping["status"].startswith("supported") and len(mapping["families"]) == 1:
            row["family_group"] = mapping["families"][0]
    return enriched
