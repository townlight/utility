"""The SQLite workflow behaviors, run against the PostgreSQL backend.

These cases copy ``tests/test_workflow.py`` onto
``civicutility.workflow_pg.UtilityWorkflowPgRepository``; that file is not
modified.  They need a disposable PostgreSQL database whose tables were
migrated with ``townlight_core.migrations.runner.upgrade_to_head``.  Set
``TOWNLIGHT_UTILITY_TEST_PG_URL`` to that database, or they skip.
"""

from __future__ import annotations

import os
import threading

import pytest
import sqlalchemy as sa

from civicutility.workflow import UtilityPolicyVersion, UtilityPrincipal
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

SECRET_NOTES = "PRIVATE resident context: do not publish or send to 311"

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


def clerk(
    actor_id: str = "clerk-1",
    name: str = "Avery Clerk",
    roles: frozenset[str] = frozenset({"utilities-clerk"}),
) -> UtilityPrincipal:
    return UtilityPrincipal(actor_id, name, roles)


def approved_policy(
    policy_id: str = "utility-payment-options",
    version: int = 3,
    citation: str = "City Utility Payment Policy 7.3",
    text: str = (
        "City-approved payment options include a short-term plan and an "
        "in-person cashier visit; staff do not process payments here."
    ),
) -> UtilityPolicyVersion:
    return UtilityPolicyVersion(
        policy_id=policy_id,
        version=version,
        title="City-approved utility payment options",
        text=text,
        citation=citation,
        approved=True,
    )


class FakeBridge:
    """Only sees public payload; records deduplicated comments and notifications."""

    def __init__(self, requests: dict[str, str] | None = None):
        self.requests = dict(requests or {"req-100": "resident-9"})
        self.calls: list[dict] = []
        self.comments: dict[str, dict] = {}
        self.notifications: list[dict] = []
        self.reads: list[str] = []
        self.fail_after_commit = 0
        self.override_resident: str | None = None
        self.override_request_id: str | None = None
        self._lock = threading.Lock()

    def read_request(self, principal: UtilityPrincipal, request_id: str) -> dict:
        if request_id not in self.requests:
            raise KeyError(request_id)
        self.reads.append(request_id)
        resident_id = (
            self.override_resident
            if self.override_resident is not None
            else self.requests[request_id]
        )
        reported_id = (
            self.override_request_id
            if self.override_request_id is not None
            else request_id
        )
        return {"request_id": reported_id, "resident_id": resident_id}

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


def new_repo(engine, bridge: FakeBridge):
    return UtilityWorkflowPgRepository(engine, bridge)


def ready_repo(engine, bridge: FakeBridge):
    repo = new_repo(engine, bridge)
    principal = clerk()
    repo.register_policy(principal, approved_policy())
    repo.open_request(principal, "req-100")
    return repo, principal


def test_named_clerk_flow_keeps_private_notes_off_bridge(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)

    reply = (
        "Per City Utility Payment Policy 7.3, city-approved payment options "
        "include a short-term plan or an in-person cashier visit. This reply "
        "does not process any payment."
    )
    saved = repo.save_draft(
        principal,
        "req-100",
        "utility-payment-options",
        3,
        reply,
        SECRET_NOTES,
    )
    assert saved["status"] == "draft"
    assert saved["revision"] == 1
    assert saved["private_notes"] == SECRET_NOTES
    assert saved["approved_by_actor_id"] is None

    result = repo.approve_reply(principal, "req-100", 1)
    assert result["delivered"] is True
    assert result["status"] == "delivered"
    receipt = result["receipt"]
    assert receipt["request_id"] == "req-100"

    assert len(bridge.comments) == 1
    assert len(bridge.notifications) == 1
    call = bridge.calls[0]
    assert call["body"] == reply
    assert call["citations"] == ("City Utility Payment Policy 7.3",)
    assert "PRIVATE" not in repr(bridge.calls)
    assert "PRIVATE" not in repr(bridge.comments)
    assert "PRIVATE" not in repr(bridge.notifications)

    workpaper = repo.get_workpaper(principal, "req-100")
    assert workpaper["private_notes"] == SECRET_NOTES
    assert workpaper["status"] == "delivered"
    assert workpaper["drafted_by_actor_id"] == "clerk-1"
    assert workpaper["approved_by_actor_id"] == "clerk-1"
    assert workpaper["approved_by_display_name"] == "Avery Clerk"
    assert workpaper["policy_version"] == 3
    assert workpaper["policy_text"] == approved_policy().text
    assert workpaper["body"] == reply
    assert workpaper["reply_id"]
    assert workpaper["idempotency_key"]
    assert workpaper["idempotency_key"] == receipt["idempotency_key"]


def test_wrong_roles_denied_every_public_method(engine):
    bridge = FakeBridge()
    repo, _ = ready_repo(engine, bridge)

    bad_principals = [
        clerk(roles=frozenset({"resident"})),
        clerk(roles=frozenset({"utilities-clerk", "resident"})),
        clerk(roles=frozenset({"intern"})),
        clerk(roles=frozenset()),
        clerk(actor_id="   "),
        clerk(name="   "),
    ]
    policy = approved_policy(policy_id="other-policy")
    for principal in bad_principals:
        with pytest.raises(PermissionError):
            repo.register_policy(principal, policy)
        with pytest.raises(PermissionError):
            repo.list_policies(principal)
        with pytest.raises(PermissionError):
            repo.open_request(principal, "req-100")
        with pytest.raises(PermissionError):
            repo.save_draft(
                principal,
                "req-100",
                "utility-payment-options",
                3,
                "body",
                SECRET_NOTES,
            )
        with pytest.raises(PermissionError):
            repo.approve_reply(principal, "req-100", 1)
        with pytest.raises(PermissionError):
            repo.retry_reply(principal, "req-100")
        with pytest.raises(PermissionError):
            repo.get_workpaper(principal, "req-100")


def test_no_resident_workpaper_accessor(engine):
    repo, _ = ready_repo(engine, FakeBridge())
    public_names = [name for name in dir(repo) if not name.startswith("_")]
    assert not any("resident" in name for name in public_names)
    assert not hasattr(repo, "get_resident_workpaper")


def test_policy_validation_and_immutability(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)

    with pytest.raises(ValueError):
        repo.register_policy(
            principal,
            UtilityPolicyVersion(
                policy_id="bad",
                version=1,
                title="Bad",
                text="text",
                citation="",
                approved=True,
            ),
        )
    with pytest.raises(ValueError):
        repo.register_policy(
            principal,
            UtilityPolicyVersion(
                policy_id="bad",
                version=1,
                title="Bad",
                text="",
                citation="Manual 1",
                approved=True,
            ),
        )
    with pytest.raises(ValueError):
        repo.register_policy(principal, approved_policy(text="changed text"))

    unapproved = UtilityPolicyVersion(
        policy_id="utility-draft-policy",
        version=1,
        title="Not approved",
        text="Draft public text",
        citation="Manual 9",
        approved=False,
    )
    repo.register_policy(principal, unapproved)
    with pytest.raises(PermissionError):
        repo.save_draft(
            principal,
            "req-100",
            "utility-draft-policy",
            1,
            "body",
            "notes",
        )
    with pytest.raises(ValueError):
        repo.save_draft(
            principal, "req-100", "unknown-policy", 1, "body", "notes"
        )

    listed = repo.list_policies(principal)
    assert [(row["policy_id"], row["version"]) for row in listed] == [
        ("utility-payment-options", 3)
    ]


def test_stale_approval_and_delivered_immutability(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal, "req-100", "utility-payment-options", 3, "first", SECRET_NOTES
    )
    revised = repo.save_draft(
        principal,
        "req-100",
        "utility-payment-options",
        3,
        "second",
        SECRET_NOTES,
        expected_revision=1,
    )
    assert revised["revision"] == 2

    with pytest.raises(ValueError):
        repo.approve_reply(principal, "req-100", 1)

    repo.approve_reply(principal, "req-100", 2)
    with pytest.raises(ValueError):
        repo.save_draft(
            principal,
            "req-100",
            "utility-payment-options",
            3,
            "late edit",
            SECRET_NOTES,
        )


def test_existing_draft_requires_expected_revision_across_repository_instances(
    engine,
):
    bridge = FakeBridge()
    first_repo, principal = ready_repo(engine, bridge)
    second_repo = new_repo(engine, bridge)
    second_repo.open_request(principal, "req-100")

    created = first_repo.save_draft(
        principal,
        "req-100",
        "utility-payment-options",
        3,
        "first body",
        SECRET_NOTES,
    )
    assert created["revision"] == 1

    with pytest.raises(ValueError, match="stale draft revision"):
        second_repo.save_draft(
            principal,
            "req-100",
            "utility-payment-options",
            3,
            "second body",
            "different notes",
            expected_revision=None,
        )

    preserved = first_repo.get_workpaper(principal, "req-100")
    assert preserved["revision"] == 1
    assert preserved["body"] == "first body"
    assert preserved["private_notes"] == SECRET_NOTES
    assert preserved["policy_version"] == 3

    updated = second_repo.save_draft(
        principal,
        "req-100",
        "utility-payment-options",
        3,
        "second body",
        SECRET_NOTES,
        expected_revision=1,
    )
    assert updated["revision"] == 2
    assert updated["body"] == "second body"


def test_request_or_resident_change_is_rejected(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal, "req-100", "utility-payment-options", 3, "reply", SECRET_NOTES
    )

    bridge.override_resident = "resident-other"
    result = repo.approve_reply(principal, "req-100", 1)
    assert result["delivered"] is False
    assert result["status"] == "approved"
    assert "changed request resident rejected" in result["error"]
    assert bridge.calls == []

    with pytest.raises(ValueError):
        repo.open_request(principal, "req-100")

    bridge.override_resident = "resident-9"
    retried = repo.retry_reply(principal, "req-100")
    assert retried["delivered"] is True
    assert len(bridge.comments) == 1


def test_wrong_bridge_request_identity_blocks_post(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal, "req-100", "utility-payment-options", 3, "reply", SECRET_NOTES
    )

    bridge.override_request_id = "req-other"
    result = repo.approve_reply(principal, "req-100", 1)
    assert result["delivered"] is False
    assert result["status"] == "approved"
    assert "changed request identity rejected" in result["error"]
    assert bridge.calls == []

    with pytest.raises(RuntimeError):
        repo.open_request(principal, "req-100")

    bridge.override_request_id = None
    retried = repo.retry_reply(principal, "req-100")
    assert retried["delivered"] is True
    assert len(bridge.comments) == 1


def test_timeout_after_bridge_commit_deduplicates_and_retries_fresh_repo(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal, "req-100", "utility-payment-options", 3, "public reply", SECRET_NOTES
    )

    bridge.fail_after_commit = 1
    first = repo.approve_reply(principal, "req-100", 1)
    assert first["delivered"] is False
    assert first["status"] == "approved"
    assert "timeout" in first["error"].lower()
    assert len(bridge.comments) == 1
    assert len(bridge.notifications) == 1

    restarted = new_repo(engine, bridge)
    before_reads = len(bridge.reads)
    second = restarted.retry_reply(principal, "req-100")
    assert second["delivered"] is True
    assert len(bridge.comments) == 1
    assert len(bridge.notifications) == 1
    assert len(bridge.calls) == 2
    assert len(bridge.reads) > before_reads
    assert second["receipt"]["comment_id"] == "comment-1"

    calls_after = len(bridge.calls)
    third = restarted.retry_reply(principal, "req-100")
    assert third["delivered"] is True
    assert third["receipt"] == second["receipt"]
    assert len(bridge.calls) == calls_after


def test_restart_recovers_exact_approval_trace(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal,
        "req-100",
        "utility-payment-options",
        3,
        "exact approved public body",
        SECRET_NOTES,
    )
    first = repo.approve_reply(principal, "req-100", 1)

    restarted = new_repo(engine, bridge)
    workpaper = restarted.get_workpaper(principal, "req-100")
    assert workpaper["status"] == "delivered"
    assert workpaper["resident_id"] == "resident-9"
    assert workpaper["body"] == "exact approved public body"
    assert workpaper["private_notes"] == SECRET_NOTES
    assert workpaper["policy_id"] == "utility-payment-options"
    assert workpaper["policy_version"] == 3
    assert workpaper["policy_citation"] == "City Utility Payment Policy 7.3"
    assert workpaper["drafted_by_actor_id"] == "clerk-1"
    assert workpaper["approved_by_actor_id"] == "clerk-1"
    assert workpaper["approved_by_display_name"] == "Avery Clerk"
    assert workpaper["idempotency_key"] == first["workpaper"]["idempotency_key"]
    assert workpaper["approval_event_id"] == first["workpaper"]["approval_event_id"]
    assert workpaper["comment_id"] == "comment-1"

    calls_before = len(bridge.calls)
    retried = restarted.retry_reply(principal, "req-100")
    assert retried["receipt"]["comment_id"] == "comment-1"
    assert len(bridge.calls) == calls_before


def test_concurrent_approvals_create_one_outbox(engine):
    bridge = FakeBridge()
    repo, principal = ready_repo(engine, bridge)
    repo.save_draft(
        principal, "req-100", "utility-payment-options", 3, "reply", SECRET_NOTES
    )

    other = new_repo(engine, bridge)
    barrier = threading.Barrier(2)
    results: list[dict | Exception] = []
    lock = threading.Lock()

    def approve(repository):
        barrier.wait()
        try:
            outcome = repository.approve_reply(principal, "req-100", 1)
        except ValueError as exc:  # losing thread hits stale/approved guard
            outcome = exc
        with lock:
            results.append(outcome)

    threads = [
        threading.Thread(target=approve, args=(repo,)),
        threading.Thread(target=approve, args=(other,)),
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join(timeout=15)

    successes = [result for result in results if isinstance(result, dict)]
    failures = [result for result in results if isinstance(result, Exception)]
    assert len(successes) == 1
    assert len(failures) == 1
    assert isinstance(failures[0], ValueError)
    assert len(bridge.comments) == 1
    assert len(bridge.notifications) == 1

    with engine.connect() as connection:
        outbox_count = connection.execute(
            sa.text(
                "SELECT COUNT(*) FROM townlight_core_handoffs "
                "WHERE scope_id = 'utilities'"
            )
        ).scalar_one()
    assert outbox_count == 1
    assert repo.get_workpaper(principal, "req-100")["status"] == "delivered"
