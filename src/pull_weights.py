"""
Download HF model revision for evaluation
"""

import argparse
import json
import os
import sys

from datetime import datetime, timezone
from pathlib import Path
from huggingface_hub import HfApi, snapshot_download

PROJECT_ROOT = Path(__file__).resolve().parents[1]

def get_default_model_root():
    """ 
    Determine where model weights should be stored.
    Priority:
    1. MODEL_STORAGE_DIR environment variable
    2. project_root/model_store for local testing
    """
    env_path = os.getenv("MODEL_STORAGE_DIR")

    if env_path:
        return Path(env_path).expanduser().resolve()
    return PROJECT_ROOT / "model_store"

def parse_args():
    parser = argparse.ArgumentParser(description="Download HF model revision for evaluation")
    
    parser.add_argument("--model-id", required=True, help="HF repository ID, e.g., Qwen/Qwen2.5-0.5B-Instruct")
    parser.add_argument("--revision", default=None, help="Git revision (branch, tag, or commit hash) to download. Defaults to the default branch if not specified.")
    parser.add_argument("--output-dir", default=None, help="Root directory for model storage. Overrides MODEL_STORAGE_DIR.")
    parser.add_argument("--dry-run", action="store_true", help="Show what would be downloaded without downloading it.")
    parser.add_argument("--max-workers", type=int, default=8, help="Maximum number of concurrent download workers.")

    return parser.parse_args()

def resolve_revision(model_id, revision=None, token=None):
    """
    Resolve a model revision to HF commit SHA.
    """
    api = HfApi(token=token)

    info = api.model_info(repo_id=model_id, revision=revision)
    if not info.sha:
        raise RuntimeError(f"Could not resolve a commit SHA for {model_id}")
    return info.sha

def build_model_path(output_root, model_id, revision):
    """
    Construct a deterministic path for a model revision
    """
    return output_root / model_id / revision

def download_model(model_id, revision, output_root, token=None, max_workers=8):
    """
    Download a HF model revision
    """
    model_path = build_model_path(output_root, model_id, revision)
    model_path.mkdir(parents=True, exist_ok=True)
    downloaded_path = snapshot_download(repo_id=model_id, revision=revision, local_dir=model_path, token=token, max_workers=max_workers)
    return Path(downloaded_path)

def dry_run_download(model_id, revision, output_root, token=None, max_workers=8):
    """
    Inspect what would be downloaded without downloading files.
    """
    model_path = build_model_path(output_root, model_id, revision)
    files = snapshot_download(repo_id=model_id,
                              revision=revision,
                              local_dir=model_path,
                              token=token,
                              max_workers=max_workers,
                              dry_run=True)
    total_bytes = sum(file.file_size for file in files if file.will_download)
    download_count = sum(1 for file in files if file.will_download)
    print(f"Files in snapshot: {len(files)}")
    print(f"Total bytes to download: {total_bytes}")
    print(f"Number of files to download: {download_count}")

    return files

def write_manifest(model_path, model_id, requested_revision, resolved_revision):
    """
    Record provenance for the downloaded model.
    """
    manifest = {
        "model_id": model_id,
        "requested_revision": requested_revision,
        "resolved_revision": resolved_revision,
        "downloaded_at": datetime.now(timezone.utc).isoformat(),
        "model_path": str(model_path),
        "source": "huggingface"
    }
    manifest_path = model_path / ".pipeline_download_manifest.json"
    with manifest_path.open("w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    return manifest_path

def main():
    args = parse_args()

    token = os.getenv("HF_TOKEN")

    if args.output_dir:
        output_root = Path(args.output_dir).expanduser().resolve()
    else:
        output_root = get_default_model_root()

    output_root.mkdir(parents=True, exist_ok=True)

    print(f"Model: {args.model_id}")
    print(f"Requested revision: {args.revision or 'current'}")

    print(f"Storage root: {output_root}")

    resolved_revision = resolve_revision(model_id=args.model_id,
                                         revision=args.revision,
                                         token=token)
    
    print(f"Resolved revision: {resolved_revision}")

    if args.dry_run:
        dry_run_download(model_id=args.model_id,
                         revision=resolved_revision,
                         output_root=output_root,
                         token=token,
                         max_workers=args.max_workers)
        return 0
    model_path = download_model(model_id=args.model_id,
                                revision=resolved_revision,
                                output_root=output_root,
                                token=token,
                                max_workers=args.max_workers)
    manifest_path = write_manifest(model_path=model_path,
                                   model_id=args.model_id,
                                   requested_revision=args.revision,
                                   resolved_revision=resolved_revision)
    print(f"Model path: {model_path}")
    print(f"Manifest path: {manifest_path}")

    return 0

if __name__ == "__main__":
    sys.exit(main())
    