from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError, OperationalError

from civicutility import main as utility_main


@pytest.mark.parametrize("blank", ["", "   ", "\t\n"])
def test_blank_workpaper_db_url_treated_as_unconfigured(
    monkeypatch: pytest.MonkeyPatch, blank: str
) -> None:
    monkeypatch.setenv("CIVICUTILITY_WORKPAPER_DB_URL", blank)
    assert utility_main._workpaper_database_url() is None


def test_workpaper_db_url_strips_whitespace(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("CIVICUTILITY_WORKPAPER_DB_URL", "  sqlite:///./utility.db  ")
    assert utility_main._workpaper_database_url() == "sqlite:///./utility.db"


def test_integrity_and_sqlalchemy_errors_map_to_409_and_503(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("CIVICUTILITY_WORKPAPER_DB_URL", "sqlite:///:memory:")
    utility_main.app.dependency_overrides[utility_main.require_agent_operator] = lambda: "op-1"
    try:

        class _ConflictRepo:
            def get_account_context(self, _id: str) -> None:
                raise IntegrityError("INSERT", {}, Exception("dup"))

        class _DownRepo:
            def get_account_context(self, _id: str) -> None:
                raise OperationalError("SELECT", {}, Exception("down"))

        client = TestClient(utility_main.app, raise_server_exceptions=False)
        monkeypatch.setattr(utility_main, "_get_workpaper_repository", lambda: _ConflictRepo())
        r409 = client.get("/api/v1/civicutility/account-context/a-1")
        assert r409.status_code == 409

        monkeypatch.setattr(utility_main, "_get_workpaper_repository", lambda: _DownRepo())
        r503 = client.get("/api/v1/civicutility/account-context/a-1")
        assert r503.status_code == 503
    finally:
        utility_main.app.dependency_overrides.clear()
