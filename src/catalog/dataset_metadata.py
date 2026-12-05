"""Small, plain-language publisher metadata; no dataset contents or inferred quality."""

import re


def plain_text(value, limit=1800):
    if not isinstance(value, str):
        return None
    value = re.sub(r"```.*?```|<[^>]*>", " ", value, flags=re.S)
    value = re.sub(
        r"[.…]*\s*See the full description on the dataset page:.*", "", value, flags=re.S
    )
    value = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", value)
    value = re.sub(r"(^|\n)\s*[#>*]+\s*", r"\1", value)
    value = re.sub(r"\s+", " ", value.replace("`", "").replace("**", "")).strip()
    return value[:limit].rstrip() + ("…" if len(value) > limit else "") if value else None


def strings(value):
    values = value if isinstance(value, list) else [value]
    return [v[:150] for v in values[:30] if isinstance(v, str) and v.strip()]


def dataset_metadata(info):
    value = getattr(info, "card_data", None)
    card = value.to_dict() if hasattr(value, "to_dict") else value or {}
    if not isinstance(card, dict):
        card = {}
    configurations = card.get("dataset_info") or []
    configurations = configurations if isinstance(configurations, list) else [configurations]
    splits, fields = [], []
    for config in configurations[:20]:
        if not isinstance(config, dict):
            continue
        declared_splits = config.get("splits")
        for split in (declared_splits if isinstance(declared_splits, list) else [])[:20]:
            if not isinstance(split, dict):
                continue
            count = split.get("num_examples")
            splits.append(
                {
                    "configuration": plain_text(config.get("config_name"), 100) or "default",
                    "split": plain_text(split.get("name"), 100) or "Unnamed",
                    "rows": count
                    if isinstance(count, int) and not isinstance(count, bool) and count >= 0
                    else None,
                }
            )
        declared_features = config.get("features")
        for feature in (declared_features if isinstance(declared_features, list) else [])[:30]:
            if isinstance(feature, dict) and isinstance(feature.get("name"), str):
                fields.append(feature["name"][:100])
    modified = getattr(info, "last_modified", None)
    return {
        "title_reported": plain_text(card.get("pretty_name"), 160),
        "description_reported": plain_text(
            card.get("description") or getattr(info, "description", None)
        ),
        "languages_reported": strings(card.get("language")),
        "tasks_reported": strings(card.get("task_categories")),
        "size_categories_reported": strings(card.get("size_categories")),
        "splits_reported": splits[:40],
        "fields_reported": list(dict.fromkeys(fields))[:30],
        "source_modified_at": modified.isoformat() if hasattr(modified, "isoformat") else None,
    }
