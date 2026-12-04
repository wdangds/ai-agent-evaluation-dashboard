"""Load a saved profiling bundle and verify its links, without profiling again."""

import argparse
import json
import subprocess
from pathlib import Path

from sqlalchemy import create_engine, func, inspect, select

from src.config import PROJECT_ROOT
from src.datasets.profile_store import initialize, links, persist, profiles, runs
from src.db import get_engine


def local_compose_url(url, published):
    """Translate a Docker-internal URL; never serialize credentials to the shell."""
    if url.host not in ("db", "localhost", "127.0.0.1", "::1"):
        raise ValueError("--local-compose requires a local/Docker database configuration")
    mappings = published.strip().splitlines()
    if not mappings:
        raise ValueError("No published database port; start the Compose db service first")
    port = int(mappings[0].rsplit(":", 1)[-1])
    if not 1 <= port <= 65535:
        raise ValueError("Invalid published database port")
    return url.set(host="127.0.0.1", port=port)


def load_and_verify(engine, report, *, init_db=False):
    if report["status"] not in ("completed", "completed_with_findings"):
        raise ValueError("Choose a completed profiling report for this loader")
    if init_db:
        initialize(engine)
    elif not inspect(engine).has_table("dataset_profile_migrations"):
        raise ValueError("Profiling tables are missing; run once with --init-db")
    persist(engine, report)
    return verify_stored_bundle(engine, report)


def verify_stored_bundle(engine, report):
    """Check a stored bundle using SELECTs only, without replaying its writes."""
    expected = {
        unit["unit_key"]: unit["profile_id"] for unit in report["units"] if "profile_id" in unit
    }
    with engine.connect() as connection:
        actual = dict(
            connection.execute(
                select(links.c.unit_key, links.c.profile_id).where(
                    links.c.run_id == report["run_id"]
                )
            ).all()
        )
        if actual != expected:
            raise ValueError("Stored run/profile links do not match the bundle")
        counts = {
            table.name: connection.scalar(select(func.count()).select_from(table))
            for table in (runs, profiles, links)
        }
    return {
        "run_id": report["run_id"],
        "status": report["status"],
        "verified_bundle_profiles": len(expected),
        "stored_totals": counts,
    }


def saved_report_path(report_path=None):
    if report_path is not None:
        return Path(report_path)
    pointer = json.loads(
        (PROJECT_ROOT / "data/processed/dataset_profiles/latest_complete.json").read_text()
    )
    return Path(pointer["report_path"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--report", type=Path, help="Defaults to the latest completed local bundle report"
    )
    parser.add_argument("--init-db", action="store_true")
    parser.add_argument(
        "--local-compose",
        action="store_true",
        help="Use Compose's published port from the Mac/host terminal",
    )
    args = parser.parse_args()
    configured = None
    engine = None
    try:
        report_path = saved_report_path(args.report)
        report = json.loads(report_path.read_text())
        configured = get_engine()
        url = configured.url
        if args.local_compose:
            result = subprocess.run(
                ["docker", "compose", "port", "db", "5432"],
                cwd=PROJECT_ROOT,
                capture_output=True,
                text=True,
                check=True,
            )
            url = local_compose_url(url, result.stdout)
        elif url.host == "db":
            raise ValueError(
                "The configured hostname db is internal to Docker; use --local-compose from the host terminal"
            )
        engine = create_engine(url, connect_args={"connect_timeout": 8}, hide_parameters=True)
        result = load_and_verify(engine, report, init_db=args.init_db)
        print(json.dumps(result, indent=2))
    except (ValueError, FileNotFoundError) as error:
        parser.exit(1, f"{error}\n")
    except Exception as error:
        # Database/driver errors can contain connection details; keep those private.
        parser.exit(
            1,
            f"Database load failed ({type(error).__name__}). Check Docker readiness and your private database configuration.\n",
        )
    finally:
        if configured is not None:
            configured.dispose()
        if engine is not None:
            engine.dispose()


if __name__ == "__main__":
    main()
