"""A migrated, disposable PostgreSQL database URL for the utility tests.

The ``pg_url`` fixture resolves the database in this order:

1. ``TOWNLIGHT_UTILITY_TEST_PG_URL`` when it is set (local throwaway server).
2. A ``pgvector/pgvector:pg16`` testcontainer when Docker and ``testcontainers[postgres]``
   are available (CI runners have Docker).
3. Otherwise the test skips with one clear reason.

Whichever source wins, the database is migrated with
``townlight_core.migrations.runner.upgrade_to_head`` and the utility schema is
created, so tests receive an empty, ready database.
"""

from __future__ import annotations

import os

import pytest
import sqlalchemy as sa

ENV_VAR = "TOWNLIGHT_UTILITY_TEST_PG_URL"
IMAGE = "pgvector/pgvector:pg16"


def _skip_reason(detail: str) -> str:
    return (
        f"{ENV_VAR} is not set and no {IMAGE} testcontainer is available: {detail}. "
        "PostgreSQL tests need a disposable database migrated with upgrade_to_head()."
    )


def _docker_reachable() -> bool:
    try:
        import docker  # type: ignore[import-untyped]

        docker.from_env().ping()
    except Exception:
        return False
    return True


def _prepare(url: str) -> None:
    """Migrate ``url`` to Core head and create the utility tables."""
    from civicutility.workflow_pg import ensure_utility_schema
    from townlight_core.migrations.runner import upgrade_to_head

    engine = sa.create_engine(url)
    try:
        with engine.connect() as connection:
            present = connection.execute(
                sa.text("SELECT to_regclass('townlight_core_source_revisions')")
            ).scalar()
        if present is None:
            previous = os.environ.get("DATABASE_URL")
            os.environ["DATABASE_URL"] = url
            try:
                upgrade_to_head()
            finally:
                if previous is None:
                    os.environ.pop("DATABASE_URL", None)
                else:
                    os.environ["DATABASE_URL"] = previous
        ensure_utility_schema(engine)
    finally:
        engine.dispose()


@pytest.fixture(scope="session")
def pg_url():
    configured = os.environ.get(ENV_VAR)
    if configured:
        _prepare(configured)
        yield configured
        return

    try:
        from testcontainers.postgres import PostgresContainer
    except ImportError:
        pytest.skip(_skip_reason("testcontainers[postgres] is not installed"))

    if not _docker_reachable():
        pytest.skip(_skip_reason("the Docker daemon is not reachable"))

    container = PostgresContainer(IMAGE)
    try:
        container.start()
    except Exception as exc:  # Docker present but the container could not start
        pytest.skip(_skip_reason(f"the container did not start ({exc})"))

    try:
        url = container.get_connection_url()
        _prepare(url)
        yield url
    finally:
        container.stop()
