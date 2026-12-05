"""Prefect entry points; domain/storage modules do not import this package."""

from prefect.cache_policies import NO_CACHE

TASK_OPTIONS = {"cache_policy": NO_CACHE, "persist_result": False, "log_prints": False}
