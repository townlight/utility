"""Test isolation for Townlight Utilities Agent-Ready tests."""

import os
import tempfile
from pathlib import Path

import pytest

for _var in (
    "TOWNLIGHT_PROFILE_ROOT",
    "CIVICUTILITY_WORKPAPER_DB_URL",
    "CIVICUTILITY_STAFF_API_KEY",
    "CIVICUTILITY_PUBLIC_AGENTS_ENABLED",
    "CIVICUTILITY_AI_TRAINING_ALLOWED",
    "CIVICUTILITY_DELEGATED_AGENTS_ENABLED",
    "CIVICUTILITY_AGENT_RATE_LIMIT_PER_MINUTE",
):
    os.environ.pop(_var, None)
os.environ["CIVICUTILITY_AGENT_ACCESS_PATH"] = str(
    Path(tempfile.gettempdir())
    / "townlight-agent-access"
    / f"civicutility-test-{os.getpid()}.json"
)
os.environ["CIVICUTILITY_TESTING"] = "1"

import civicutility.main as main_module  # noqa: E402


@pytest.fixture(autouse=True)
def _reset_public_rate_limiter():
    limiter = getattr(main_module.app.state, "public_rate_limiter", None)
    if limiter is not None:
        limiter.reset()
    main_module._dispose_workpaper_repository()
    main_module._workpaper_db_url = None
    yield
    if limiter is not None:
        limiter.reset()
    main_module._dispose_workpaper_repository()
    main_module._workpaper_db_url = None
