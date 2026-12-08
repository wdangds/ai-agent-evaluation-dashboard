"""Dataset identities and passive provider access, independent of benchmark names."""

import gzip
import json
import os
import re
from dataclasses import dataclass, field
from fnmatch import fnmatch
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from urllib.parse import quote, urlparse

import requests

from src.config import PROJECT_ROOT

BUNDLE = PROJECT_ROOT / "config/dataset_bundle.json"


@dataclass(frozen=True)
class DatasetBundle:
    """Dynamic catalog membership plus optional, separately reviewed source overrides.

    Legacy source lists remain readable for frozen experiments and custom bundles.
    New discovery rows never need to be copied into the checked-in configuration.
    """

    data: dict

    @classmethod
    def load(cls, path=BUNDLE):
        path = Path(path)
        raw = path.read_bytes()
        return cls(json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw))

    @property
    def sources(self):
        if "source_overrides" in self.data and "sources" in self.data:
            raise ValueError("Use source_overrides or legacy sources, not both")
        return self.data.get("source_overrides", self.data.get("sources", []))

    @property
    def default_scope(self):
        value = self.data.get("default_scope", "reviewed")
        if value not in {"catalog", "reviewed"}:
            raise ValueError("Unknown dataset bundle scope")
        return value

    @property
    def full_policy(self):
        return PROJECT_ROOT / self.data.get("catalog", {}).get(
            "profiling_policy", "config/dataset_full_profiles.json"
        )

    def reviewed(self):
        """The legacy reviewed-file runner sees only explicit file/answer declarations."""
        return {
            **{key: value for key, value in self.data.items() if key != "source_overrides"},
            "sources": self.sources,
        }

    def source_for(self, row):
        if (row.get("source") or {}).get("provider"):
            return DatasetSource.from_config(row)
        for value in self.sources:
            source = DatasetSource.from_config(value)
            if source.repository == row["repository"]:
                return source
        return DatasetSource.from_config(row)

    def resolve(self, snapshot):
        """Freeze every retained dataset version; reviews never approve sibling revisions."""
        from src.datasets.previews import source_rows
        from src.evaluation.execution_bundle import digest

        if (
            self.data.get("catalog", {}).get("selection", "all_retained_dataset_versions")
            != "all_retained_dataset_versions"
        ):
            raise ValueError("Unsupported catalog selection")
        if "sections" in snapshot:
            section = snapshot["sections"]["catalog"]
            snapshot = section.get("value", section)
        elif "datasets" in snapshot and "catalog_run_id" in snapshot:
            snapshot = {
                "state": "ready",
                "run_id": snapshot["catalog_run_id"],
                "records": snapshot["datasets"],
            }
        datasets = []
        for row in source_rows(snapshot):
            try:
                source = self.source_for(row)
            except ValueError:
                datasets.append(
                    {
                        **row,
                        "source_resolution_error": "unsupported_source_definition",
                        "reviewed_units": [],
                    }
                )
                continue
            reviewed = next(
                (
                    override
                    for override in self.sources
                    if DatasetSource.from_config(override).repository == row["repository"]
                    and override["revision"] == row["revision"]
                ),
                None,
            )
            datasets.append(
                {
                    **row,
                    "source": source.definition(),
                    "reviewed_units": (reviewed or {}).get("units", []),
                }
            )
        return {
            "schema": "resolved-dataset-bundle-v1",
            "bundle_id": self.data["bundle_id"],
            "configuration_sha256": digest(self.data),
            "catalog_run_id": snapshot["run_id"],
            "selection": "all_retained_dataset_versions",
            "expected_entry_ids": sorted(row["entry_id"] for row in datasets),
            "datasets": datasets,
        }


@dataclass(frozen=True)
class DatasetSource:
    repository: str
    provider: str
    upstream: str
    path: str = ""
    head_ref: str = "HEAD"
    documentation_path: str = "README.md"
    exclude_paths: tuple = field(default_factory=tuple)
    schema: str | dict | None = None

    def __post_init__(self):
        pattern = (
            r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+"
            if self.provider == "github"
            else r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)?"
        )
        if self.provider not in {"github", "huggingface"} or not re.fullmatch(
            pattern, self.upstream
        ):
            raise ValueError("Unsupported provider or repository")
        for path in (self.path, self.documentation_path):
            if path and (path.startswith("/") or ".." in PurePosixPath(path).parts):
                raise ValueError("Source paths must stay inside the repository")
        if self.schema is not None:
            from src.datasets.profiling import adapter_spec

            adapter_spec(self.schema)

    @classmethod
    def from_config(cls, value):
        """Explicit identity wins; legacy manifests can be interpreted without name rules."""
        transport = value.get("source") or {}
        if "kind" in transport and "provider" not in transport:
            # Evaluation cache/runner instructions are not upstream repository paths.
            transport = {}
        repository = value.get("repository")
        provider = transport.get("provider")
        upstream = transport.get("repository")
        if not upstream:
            url = urlparse(value.get("metadata_url", ""))
            parts = url.path.strip("/").split("/")
            if url.hostname == "api.github.com" and parts[0] == "repos":
                provider, upstream = "github", "/".join(parts[1:3])
            elif url.hostname == "huggingface.co" and parts[:2] == ["api", "datasets"]:
                provider, upstream = (
                    "huggingface",
                    url.path.split("/api/datasets/", 1)[1].split("/revision/", 1)[0],
                )
            elif repository:
                provider = "github" if repository.startswith("github:") else "huggingface"
                parts = repository.removeprefix("github:").split("/")
                if provider == "github" and len(parts) > 2:
                    raise ValueError("GitHub logical subsets require an explicit source path")
                upstream = "/".join(parts)
        provider = provider or "huggingface"
        repository = repository or (f"github:{upstream}" if provider == "github" else upstream)
        return cls(
            repository,
            provider,
            upstream or "",
            transport.get("path", ""),
            transport.get("head_ref", "HEAD"),
            transport.get("documentation_path", "README.md"),
            tuple(transport.get("exclude_paths", [])),
            transport.get("schema"),
        )

    @classmethod
    def for_record(cls, row):
        return DatasetBundle.load().source_for(row)

    def definition(self):
        return {
            "provider": self.provider,
            "repository": self.upstream,
            "path": self.path,
            "head_ref": self.head_ref,
            "documentation_path": self.documentation_path,
            "exclude_paths": list(self.exclude_paths),
            "schema": self.schema,
        }

    def web_url(self, revision):
        base = (
            "https://github.com" if self.provider == "github" else "https://huggingface.co/datasets"
        )
        return f"{base}/{self.upstream}/tree/{quote(revision, safe='')}{'/' + self.path if self.path else ''}"

    def file_url(self, revision, path, *, raw=False):
        path = quote(path, safe="/")
        if self.provider == "github":
            return f"https://raw.githubusercontent.com/{self.upstream}/{revision}/{path}"
        return f"https://huggingface.co/datasets/{self.upstream}/{'raw' if raw else 'resolve'}/{revision}/{path}"

    def includes(self, path):
        relative = path.removeprefix(self.path.rstrip("/") + "/") if self.path else path
        return (not self.path or path.startswith(self.path.rstrip("/") + "/")) and not any(
            fnmatch(relative, pattern) for pattern in self.exclude_paths
        )

    def github_json(self, endpoint, *, get=None):
        headers = {"Accept": "application/vnd.github+json"}
        if token := os.getenv("GITHUB_TOKEN"):
            headers["Authorization"] = f"Bearer {token}"
        # Endpoint construction is internal: credentials never go to source-supplied URLs.
        response = (get or requests.get)(
            f"https://api.github.com/repos/{self.upstream}{endpoint}", timeout=30, headers=headers
        )
        response.raise_for_status()
        return response.json()

    def head(self, *, get=None):
        return self.github_json(f"/commits/{quote(self.head_ref, safe='')}", get=get)["sha"]

    def info(self, revision, *, api=None, get=None):
        if self.provider == "huggingface":
            return api.dataset_info(
                self.upstream, revision=revision, timeout=30, expand=["sha", "private", "gated"]
            )
        repo = self.github_json("", get=get)
        commit = self.github_json(f"/commits/{revision}", get=get)
        return SimpleNamespace(sha=commit["sha"], private=repo.get("private"), gated=False)

    def tree(self, revision, *, api=None, get=None):
        if self.provider == "huggingface":
            yield from api.list_repo_tree(
                self.upstream, repo_type="dataset", revision=revision, recursive=True, token=False
            )
            return
        from huggingface_hub import RepoFile

        commit = self.github_json(f"/git/commits/{revision}", get=get)
        tree_sha = commit["tree"]["sha"]
        for part in PurePosixPath(self.path).parts:
            parent = self.github_json(f"/git/trees/{tree_sha}", get=get)
            child = next(
                (
                    item
                    for item in parent["tree"]
                    if item["path"] == part and item["type"] == "tree"
                ),
                None,
            )
            if child is None or parent.get("truncated") is not False:
                raise ValueError("Configured repository subtree is unavailable or incomplete")
            tree_sha = child["sha"]
        tree = self.github_json(f"/git/trees/{tree_sha}?recursive=1", get=get)
        if tree.get("truncated") is not False:
            raise ValueError("Incomplete provider tree; full coverage cannot be claimed")
        for item in tree["tree"]:
            if item["type"] == "blob" and item.get("mode") != "120000":
                path = f"{self.path}/{item['path']}" if self.path else item["path"]
                yield RepoFile(path=path, size=item["size"], oid=item["sha"])
