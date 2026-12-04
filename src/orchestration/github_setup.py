"""Configure encrypted pipeline secrets through stdin; never print their values."""

import argparse
import json
import re
import subprocess

from prefect.settings import get_current_settings

from src.datasets.hosted_database import configured_url

DEFAULT_REPOSITORY = "wdangds/ai-agent-evaluation-dashboard"


def configure_secrets(repository, *, include_prefect_cloud=False):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repository):
        raise ValueError("Choose a GitHub repository as OWNER/REPOSITORY")
    values = {"DATASET_DATABASE_URL": configured_url().render_as_string(hide_password=False)}
    if include_prefect_cloud:
        settings = get_current_settings()
        if (
            not settings.api.url
            or "api.prefect.cloud" not in settings.api.url
            or not settings.api.key
        ):
            raise ValueError(
                "Log in to your Prefect Cloud workspace before configuring its secrets"
            )
        values.update(
            PREFECT_API_URL=settings.api.url, PREFECT_API_KEY=settings.api.key.get_secret_value()
        )
    configured = []
    for name, value in values.items():
        try:
            subprocess.run(
                ["gh", "secret", "set", name, "--repo", repository],
                input=value,
                text=True,
                capture_output=True,
                check=True,
                timeout=30,
            )
        except Exception:
            raise RuntimeError(
                f"Could not configure GitHub secret {name}; check repository access"
            ) from None
        configured.append(name)
    return {"repository": repository, "configured_secret_names": configured}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=DEFAULT_REPOSITORY)
    parser.add_argument(
        "--apply",
        action="store_true",
        required=True,
        help="Store encrypted secrets in this repository",
    )
    parser.add_argument("--include-prefect-cloud", action="store_true")
    args = parser.parse_args()
    try:
        print(
            json.dumps(
                configure_secrets(args.repo, include_prefect_cloud=args.include_prefect_cloud),
                indent=2,
            )
        )
    except (ValueError, RuntimeError) as error:
        parser.exit(1, f"{error}\n")
    except Exception:
        parser.exit(1, "Secret setup failed; verify private configuration and GitHub access.\n")


if __name__ == "__main__":
    main()
