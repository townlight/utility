"""Copy a Utilities SQLite workflow store into Core's PostgreSQL tables.

Builds a SQLite store with one delivered reply and one pending reply, runs
``migrate`` twice, and checks that every policy, request, workpaper, approval
event and outbox row survives with the same reply id and idempotency key, that
the delivered receipt is a durable receipt, and that the SQLite file is not
touched.  Needs ``TOWNLIGHT_UTILITY_TEST_PG_URL``; skips otherwise.
"""

from __future__ import annotations

import hashlib
import os
import threading

import pytest
import sqlalchemy as sa

from civicutility.migrate_sqlite_to_pg import migrate
from civicutility.workflow import (
    UtilityPolicyVersion,
    UtilityPrincipal,
    UtilityWorkflowRepository,
)
from civicutility.workflow_pg import (
    UtilityWorkflowPgRepository,
    ensure_utility_schema,
)

PG_URL = os.environ.get("TOWNLIGHT_UTILITY_TEST_PG_URL")

pytestmark = pytest.mark.skipif(
    not PG_URL,
    reason="TOWNLIGHT_UTILITY_TEST_PG_URL is not set; PostgreSQL tests need a disposable "
    "database migrated with upgrade_to_head()",
)

_TABLES = (
    "townlight_core_handoff_receipts",
    "townlight_core_handoffs",
    "townlight_core_source_links",
    "townlight_core_source_approvals",
    "townlight_core_source_revisions",
    "townlight_core_source_items",
    "utility_policies",
    "utility_requests",
    "utility_workpapers",
    "utility_approval_events",
)

SECRET_NOTES = "PRIVATE resident context: do not publish or send to 311"


@pytest.fixture(scope="session", autouse=True)
def _schema():
    if not PG_URL:
        return
    engine = sa.create_engine(PG_URL)
    try:
        with engine.connect() as connection:
            present = connection.execute(
                sa.text("SELECT to_regclass('townlight_core_source_revisions')")
            ).scalar()
        if present is None:
            from townlight_core.migrations.runner import upgrade_to_head

            os.environ["DATABASE_URL"] = PG_URL
            upgrade_to_head()
        ensure_utility_schema(engine)
    finally:
        engine.dispose()


@pytest.fixture()
def engine():
    created = sa.create_engine(PG_URL)
    with created.begin() as connection:
        connection.execute(sa.text(f"TRUNCATE {', '.join(_TABLES)}"))
    try:
        yield created
    finally:
        created.dispose()


def clerk() -> UtilityPrincipal:
    return UtilityPrincipal("clerk-1", "Avery Clerk", frozenset({"utilities-clerk"}))


def approved_policy() -> UtilityPolicyVersion:
    return UtilityPolicyVersion(
        policy_id="utility-payment-options",
        version=3,
        title="City-approved utility payment options",
        text=(
            "City-approved payment options include a short-term plan and an "
            "in-person cashier visit; staff do not process payments here."
        ),
        citation="City Utility Payment Policy 7.3",
        approved=True,
    )


class FakeBridge:
    """Records deduplicated comments and notifications."""

    def __init__(self, requests: dict[str, str]):
        self.requests = dict(requests)
        self.calls: list[dict] = []
        self.comments: dict[str, dict] = {}
        self.notifications: list[dict] = []
        self.fail_after_commit = 0
        self._lock = threading.Lock()

    def read_request(self, principal: UtilityPrincipal, request_id: str) -> dict:
        return {"request_id": request_id, "resident_id": self.requests[request_id]}

    def post_reply(
        self,
        principal: UtilityPrincipal,
        request_id: str,
        body: str,
        citations: tuple[str, ...],
        idempotency_key: str,
    ) -> dict:
        with self._lock:
            self.calls.append(
                {
                    "request_id": request_id,
                    "body": body,
                    "citations": tuple(citations),
                    "idempotency_key": idempotency_key,
                }
            )
            if idempotency_key not in self.comments:
                comment_id = f"comment-{len(self.comments) + 1}"
                self.comments[idempotency_key] = {
                    "request_id": request_id,
                    "comment_id": comment_id,
                    "idempotency_key": idempotency_key,
                    "revision": len(self.comments) + 1,
                }
                self.notifications.append(
                    {"request_id": request_id, "comment_id": comment_id}
                )
            receipt = dict(self.comments[idempotency_key])
        if self.fail_after_commit:
            self.fail_after_commit -= 1
            raise TimeoutError("simulated timeout after bridge commit")
        return receipt


def _build_sqlite_store(path, bridge: FakeBridge):
    repo = UtilityWorkflowRepository(str(path), bridge)
    principal = clerk()
    repo.register_policy(principal, approved_policy())
    for request_id in ("req-100", "req-200"):
        repo.open_request(principal, request_id)
        repo.save_draft(
            principal,
            request_id,
            "utility-payment-options",
            3,
            f"public reply for {request_id}",
            SECRET_NOTES,
        )
    delivered = repo.approve_reply(principal, "req-100", 1)
    assert delivered["delivered"] is True

    bridge.fail_after_commit = 1
    pending = repo.approve_reply(principal, "req-200", 1)
    assert pending["delivered"] is False
    assert pending["status"] == "approved"
    return repo, principal


def test_migration_preserves_replies_events_and_receipts(tmp_path, engine):
    sqlite_path = tmp_path / "utilities.sqlite3"
    bridge = FakeBridge({"req-100": "resident-9", "req-200": "resident-10"})
    _build_sqlite_store(sqlite_path, bridge)
    before = hashlib.sha256(sqlite_path.read_bytes()).hexdigest()

    report = migrate(sqlite_path, engine)
    assert report["scope_id"] == "utilities"
    assert report["found"] == {
        "policies": 1,
        "requests": 2,
        "workpapers": 2,
        "approval_events": 2,
        "handoffs": 2,
        "receipts": 1,
    }
    assert report["inserted"] == report["found"]
    assert report["skipped"] == dict.fromkeys(report["found"], 0)

    with engine.connect() as connection:
        events = connection.execute(
            sa.text(
                "SELECT event_id, reply_id, idempotency_key "
                "FROM utility_approval_events ORDER BY request_id"
            )
        ).all()
        handoffs = connection.execute(
            sa.text(
                "SELECT correlation_id, idempotency_key, status "
                "FROM townlight_core_handoffs WHERE scope_id = 'utilities' "
                "ORDER BY correlation_id"
            )
        ).all()
        receipts = connection.execute(
            sa.text(
                "SELECT COUNT(*) FROM townlight_core_handoff_receipts "
                "WHERE scope_id = 'utilities'"
            )
        ).scalar_one()
        revisions = connection.execute(
            sa.text(
                "SELECT COUNT(*) FROM townlight_core_source_revisions "
                "WHERE scope_id = 'utilities'"
            )
        ).scalar_one()
        approvals = connection.execute(
            sa.text(
                "SELECT COUNT(*) FROM townlight_core_source_approvals "
                "WHERE scope_id = 'utilities'"
            )
        ).scalar_one()
        links = connection.execute(
            sa.text(
                "SELECT COUNT(*) FROM townlight_core_source_links "
                "WHERE scope_id = 'utilities' AND target_kind = 'utility_request'"
            )
        ).scalar_one()

    handoffs_by_reply = {row.correlation_id: row for row in handoffs}
    assert len(events) == 2
    assert len(handoffs_by_reply) == 2
    assert receipts == 1
    assert revisions == 2
    assert approvals == 2
    assert links == 1

    repo = UtilityWorkflowPgRepository(engine, bridge)
    principal = clerk()
    delivered = repo.get_workpaper(principal, "req-100")
    pending = repo.get_workpaper(principal, "req-200")
    assert delivered["status"] == "delivered"
    assert delivered["comment_id"] == "comment-1"
    assert pending["status"] == "approved"
    assert delivered["reply_id"] in handoffs_by_reply
    assert pending["reply_id"] in handoffs_by_reply
    assert (
        delivered["idempotency_key"]
        == handoffs_by_reply[delivered["reply_id"]].idempotency_key
    )
    assert (
        pending["idempotency_key"]
        == handoffs_by_reply[pending["reply_id"]].idempotency_key
    )
    assert handoffs_by_reply[delivered["reply_id"]].status == "delivered"
    assert handoffs_by_reply[pending["reply_id"]].status == "pending"
    assert {event.reply_id for event in events} == {
        delivered["reply_id"],
        pending["reply_id"],
    }

    durable = repo.retry_reply(principal, "req-100")
    assert durable["delivered"] is True
    assert durable["receipt"]["comment_id"] == "comment-1"
    assert durable["receipt"]["idempotency_key"] == delivered["idempotency_key"]

    before_notifications = len(bridge.notifications)
    retried = repo.retry_reply(principal, "req-200")
    assert retried["delivered"] is True
    assert len(bridge.notifications) == before_notifications
    assert retried["receipt"]["idempotency_key"] == pending["idempotency_key"]

    second = migrate(sqlite_path, engine)
    assert second["inserted"] == dict.fromkeys(second["found"], 0)
    assert second["skipped"] == second["found"]
    assert hashlib.sha256(sqlite_path.read_bytes()).hexdigest() == before
