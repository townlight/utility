"""PostgreSQL-backed Utilities reply workflow on Townlight Core's shared stores.

This is the second backend for ``civicutility.workflow``.  It keeps Utilities'
staff-only authorization, policy immutability, optimistic draft revisions,
approval trace and bridge delivery semantics, while storing the records on
PostgreSQL:

* approvals and published sources live in Core's ``source_approval`` tables
  (``townlight_core_source_items``/``_revisions``/``_approvals``/``_links``)
  under ``scope_id="utilities"``.  One source item per 311 request; the source
  revision is appended at approval time with the exact policy snapshot, body
  and citation, and the publication link is recorded when the bridge accepts
  the reply.
* the reply outbox lives in Core's ``handoff`` tables.  The handoff
  ``idempotency_key`` is Utilities' outbox key and ``correlation_id`` is the
  stable ``reply_id``, so an exact retry returns the first delivery receipt
  and the bridge is never asked to send the same reply twice.
* policies, request links, workpapers and the approval-event ledger have no
  Core counterpart and stay in Utilities-owned ``utility_`` tables created by
  ``ensure_utility_schema`` below.

The SQLite backend remains the default; choosing a backend at runtime is a
later work order.  Utilities permits self-approval today, so the default
``SelfApprovalPolicy`` here is ``allow``.
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Connection, Engine

from townlight_core.handoff import HandoffStore, NotFound as HandoffNotFound
from townlight_core.source_approval import SourceApprovalRepository
from townlight_core.source_approval.policy import SelfApprovalPolicy

from civicutility.workflow import (
    UtilityPolicyVersion,
    UtilityPrincipal,
    _authorize,
    _now,
)

SCOPE_ID = "utilities"
REQUEST_TARGET_KIND = "utility_request"

_UTILITY_SCHEMA = (
    """
    CREATE TABLE IF NOT EXISTS utility_policies (
        policy_id text NOT NULL,
        version integer NOT NULL CHECK (version >= 1),
        title text NOT NULL,
        text text NOT NULL,
        citation text NOT NULL,
        approved boolean NOT NULL,
        PRIMARY KEY (policy_id, version)
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS utility_requests (
        request_id text PRIMARY KEY,
        resident_id text NOT NULL,
        opened_by_actor_id text NOT NULL,
        opened_by_display_name text NOT NULL,
        opened_at text NOT NULL
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS utility_workpapers (
        request_id text PRIMARY KEY,
        resident_id text NOT NULL,
        policy_id text NOT NULL,
        policy_version integer NOT NULL,
        policy_title text NOT NULL,
        policy_text text NOT NULL,
        policy_citation text NOT NULL,
        body text NOT NULL,
        private_notes text NOT NULL,
        drafted_by_actor_id text NOT NULL,
        drafted_by_display_name text NOT NULL,
        drafted_at text NOT NULL,
        revision integer NOT NULL,
        status text NOT NULL,
        approved_body text,
        approved_citation text,
        approved_policy_id text,
        approved_policy_version integer,
        approved_policy_title text,
        approved_policy_text text,
        approved_by_actor_id text,
        approved_by_display_name text,
        approved_at text,
        reply_id text,
        idempotency_key text,
        comment_id text,
        delivered_at text,
        approval_event_id text,
        source_identifier text,
        source_revision integer,
        handoff_id text,
        last_error text
    )
    """,
    """
    CREATE TABLE IF NOT EXISTS utility_approval_events (
        event_id text PRIMARY KEY,
        request_id text NOT NULL,
        resident_id text NOT NULL,
        reply_id text NOT NULL,
        idempotency_key text NOT NULL,
        policy_id text NOT NULL,
        policy_version integer NOT NULL,
        policy_title text NOT NULL,
        policy_text text NOT NULL,
        policy_citation text NOT NULL,
        body text NOT NULL,
        citation text NOT NULL,
        drafted_by_actor_id text NOT NULL,
        drafted_by_display_name text NOT NULL,
        approved_by_actor_id text NOT NULL,
        approved_by_display_name text NOT NULL,
        revision integer NOT NULL,
        approved_at text NOT NULL,
        comment_id text,
        delivered_at text
    )
    """,
)


def ensure_utility_schema(engine: Engine | Connection) -> None:
    """Create Utilities' companion tables beside Core's shared tables."""
    if isinstance(engine, Engine):
        with engine.begin() as connection:
            for statement in _UTILITY_SCHEMA:
                connection.execute(text(statement))
    else:
        for statement in _UTILITY_SCHEMA:
            engine.execute(text(statement))


def _handoff_payload(
    request_id: str, reply_id: str, body: str, citation: str
) -> dict[str, Any]:
    """Stable handoff payload used for idempotent enqueue and migration."""
    return {
        "request_id": request_id,
        "reply_id": reply_id,
        "body": body,
        "citation": citation,
    }


def _policy_dict(row: Any) -> dict:
    return {
        "policy_id": row["policy_id"],
        "version": row["version"],
        "title": row["title"],
        "text": row["text"],
        "citation": row["citation"],
        "approved": bool(row["approved"]),
    }


def _workpaper_dict(row: Any) -> dict:
    approved = row["approved_body"] is not None
    return {
        "request_id": row["request_id"],
        "resident_id": row["resident_id"],
        "status": row["status"],
        "revision": row["revision"],
        "policy_id": row["approved_policy_id"] if approved else row["policy_id"],
        "policy_version": (
            row["approved_policy_version"] if approved else row["policy_version"]
        ),
        "policy_title": (
            row["approved_policy_title"] if approved else row["policy_title"]
        ),
        "policy_text": (
            row["approved_policy_text"] if approved else row["policy_text"]
        ),
        "policy_citation": (
            row["approved_citation"] if approved else row["policy_citation"]
        ),
        "draft_body": row["body"],
        "body": row["approved_body"] if approved else row["body"],
        "private_notes": row["private_notes"],
        "drafted_by_actor_id": row["drafted_by_actor_id"],
        "drafted_by_display_name": row["drafted_by_display_name"],
        "drafted_at": row["drafted_at"],
        "approved_body": row["approved_body"],
        "approved_citation": row["approved_citation"],
        "approved_by_actor_id": row["approved_by_actor_id"],
        "approved_by_display_name": row["approved_by_display_name"],
        "approved_at": row["approved_at"],
        "reply_id": row["reply_id"],
        "idempotency_key": row["idempotency_key"],
        "comment_id": row["comment_id"],
        "delivered_at": row["delivered_at"],
        "approval_event_id": row["approval_event_id"],
    }


def _durable_receipt(receipt: dict[str, Any]) -> dict:
    return {
        "request_id": receipt["request_id"],
        "comment_id": receipt["comment_id"],
        "idempotency_key": receipt["idempotency_key"],
        "revision": receipt["revision"],
    }


class UtilityWorkflowPgRepository:
    """Utilities' workflow store backed by Townlight Core's PostgreSQL tables."""

    def __init__(
        self,
        engine: Engine,
        bridge: Any,
        *,
        self_approval_policy: SelfApprovalPolicy | str = SelfApprovalPolicy.ALLOW,
        scope_id: str = SCOPE_ID,
    ) -> None:
        if not isinstance(engine, Engine):
            raise TypeError("engine must be a SQLAlchemy Engine")
        self.engine = engine
        self.bridge = bridge
        self.scope_id = scope_id
        self.self_approval_policy = SelfApprovalPolicy(self_approval_policy)
        ensure_utility_schema(engine)

    # -- helpers ----------------------------------------------------------
    def _source_repository(self, connection: Connection) -> SourceApprovalRepository:
        return SourceApprovalRepository(
            connection, self_approval_policy=self.self_approval_policy
        )

    def _handoff_store(self, connection: Connection | None = None) -> HandoffStore:
        return HandoffStore(connection if connection is not None else self.engine)

    def _handoff(self, handoff_id: str) -> dict[str, Any]:
        try:
            return self._handoff_store().get(handoff_id, scope_id=self.scope_id)
        except HandoffNotFound as exc:
            raise ValueError("no approved reply to retry") from exc

    # -- policies ---------------------------------------------------------
    def register_policy(
        self, principal: UtilityPrincipal, policy: UtilityPolicyVersion
    ) -> dict:
        _authorize(principal)
        if not isinstance(policy, UtilityPolicyVersion):
            raise TypeError("UtilityPolicyVersion required")
        policy_id = policy.policy_id.strip() if isinstance(policy.policy_id, str) else ""
        title = policy.title.strip() if isinstance(policy.title, str) else ""
        text_body = policy.text.strip() if isinstance(policy.text, str) else ""
        citation = (
            policy.citation.strip() if isinstance(policy.citation, str) else ""
        )
        if not policy_id or not title:
            raise ValueError("policy_id and title are required")
        if not isinstance(policy.version, int) or policy.version < 1:
            raise ValueError("policy version must be a positive integer")
        if not text_body:
            raise ValueError("public policy text is required")
        if not citation:
            raise ValueError("policy citation is required")
        with self.engine.begin() as conn:
            existing = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_policies "
                        "WHERE policy_id = :policy_id AND version = :version"
                    ),
                    {"policy_id": policy_id, "version": policy.version},
                )
                .mappings()
                .first()
            )
            if existing is not None:
                unchanged = (
                    existing["title"] == title
                    and existing["text"] == text_body
                    and existing["citation"] == citation
                    and bool(existing["approved"]) == bool(policy.approved)
                )
                if not unchanged:
                    raise ValueError("immutable policy version conflict")
                return _policy_dict(existing)
            conn.execute(
                text(
                    "INSERT INTO utility_policies "
                    "(policy_id, version, title, text, citation, approved) "
                    "VALUES (:policy_id, :version, :title, :text, :citation, :approved) "
                    "ON CONFLICT (policy_id, version) DO NOTHING"
                ),
                {
                    "policy_id": policy_id,
                    "version": policy.version,
                    "title": title,
                    "text": text_body,
                    "citation": citation,
                    "approved": bool(policy.approved),
                },
            )
            row = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_policies "
                        "WHERE policy_id = :policy_id AND version = :version"
                    ),
                    {"policy_id": policy_id, "version": policy.version},
                )
                .mappings()
                .one()
            )
            if (
                row["title"] != title
                or row["text"] != text_body
                or row["citation"] != citation
                or bool(row["approved"]) != bool(policy.approved)
            ):
                raise ValueError("immutable policy version conflict")
            return _policy_dict(row)

    def list_policies(self, principal: UtilityPrincipal) -> list[dict]:
        _authorize(principal)
        with self.engine.begin() as conn:
            rows = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_policies WHERE approved = true "
                        "ORDER BY policy_id, version"
                    )
                )
                .mappings()
                .all()
            )
        return [_policy_dict(row) for row in rows]

    # -- request link -----------------------------------------------------
    def open_request(self, principal: UtilityPrincipal, request_id: str) -> dict:
        _authorize(principal)
        if not isinstance(request_id, str) or not request_id.strip():
            raise ValueError("request_id is required")
        request = self.bridge.read_request(principal, request_id)
        if not isinstance(request, dict):
            raise TypeError("bridge returned invalid request")
        bridge_request_id = request.get("request_id")
        resident_id = request.get("resident_id")
        if bridge_request_id != request_id:
            raise RuntimeError("bridge request identity mismatch")
        if not isinstance(resident_id, str) or not resident_id.strip():
            raise RuntimeError("existing request has no resident_id")
        opened_at = _now()
        with self.engine.begin() as conn:
            existing = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_requests "
                        "WHERE request_id = :request_id FOR UPDATE"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
            if existing is not None:
                if existing["resident_id"] != resident_id:
                    raise ValueError("request resident changed")
                return dict(existing)
            conn.execute(
                text(
                    "INSERT INTO utility_requests "
                    "(request_id, resident_id, opened_by_actor_id, "
                    " opened_by_display_name, opened_at) "
                    "VALUES (:request_id, :resident_id, :actor_id, :display_name, :opened_at)"
                ),
                {
                    "request_id": request_id,
                    "resident_id": resident_id,
                    "actor_id": principal.actor_id.strip(),
                    "display_name": principal.display_name.strip(),
                    "opened_at": opened_at,
                },
            )
            row = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_requests "
                        "WHERE request_id = :request_id"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .one()
            )
            return dict(row)

    # -- drafting ---------------------------------------------------------
    def save_draft(
        self,
        principal: UtilityPrincipal,
        request_id: str,
        policy_id: str,
        policy_version: int,
        body: str,
        private_notes: str,
        expected_revision: int | None = None,
    ) -> dict:
        _authorize(principal)
        if not isinstance(body, str) or not body.strip():
            raise ValueError("public reply body is required")
        if not isinstance(private_notes, str):
            raise TypeError("private_notes must be text")
        with self.engine.begin() as conn:
            request = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_requests "
                        "WHERE request_id = :request_id FOR UPDATE"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
            if request is None:
                raise ValueError("request must be opened first")
            policy = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_policies "
                        "WHERE policy_id = :policy_id AND version = :version"
                    ),
                    {"policy_id": policy_id, "version": policy_version},
                )
                .mappings()
                .first()
            )
            if policy is None:
                raise ValueError("approved policy version not found")
            if not bool(policy["approved"]):
                raise PermissionError("policy version is not approved")
            existing = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_workpapers "
                        "WHERE request_id = :request_id FOR UPDATE"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
            now = _now()
            if existing is None:
                revision = 1
                conn.execute(
                    text(
                        "INSERT INTO utility_workpapers "
                        "(request_id, resident_id, policy_id, policy_version, "
                        " policy_title, policy_text, policy_citation, body, "
                        " private_notes, drafted_by_actor_id, "
                        " drafted_by_display_name, drafted_at, revision, status) "
                        "VALUES (:request_id, :resident_id, :policy_id, :policy_version, "
                        " :policy_title, :policy_text, :policy_citation, :body, "
                        " :private_notes, :actor_id, :display_name, :drafted_at, "
                        " :revision, 'draft')"
                    ),
                    {
                        "request_id": request_id,
                        "resident_id": request["resident_id"],
                        "policy_id": policy["policy_id"],
                        "policy_version": policy["version"],
                        "policy_title": policy["title"],
                        "policy_text": policy["text"],
                        "policy_citation": policy["citation"],
                        "body": body,
                        "private_notes": private_notes,
                        "actor_id": principal.actor_id.strip(),
                        "display_name": principal.display_name.strip(),
                        "drafted_at": now,
                        "revision": revision,
                    },
                )
            else:
                if existing["status"] != "draft":
                    raise ValueError("approved or delivered workpaper is immutable")
                if (
                    expected_revision is None
                    or expected_revision != existing["revision"]
                ):
                    raise ValueError("stale draft revision")
                if existing["resident_id"] != request["resident_id"]:
                    raise ValueError("request resident changed")
                revision = existing["revision"] + 1
                conn.execute(
                    text(
                        "UPDATE utility_workpapers SET policy_id = :policy_id, "
                        "policy_version = :policy_version, "
                        "policy_title = :policy_title, policy_text = :policy_text, "
                        "policy_citation = :policy_citation, body = :body, "
                        "private_notes = :private_notes, "
                        "drafted_by_actor_id = :actor_id, "
                        "drafted_by_display_name = :display_name, "
                        "drafted_at = :drafted_at, revision = :revision "
                        "WHERE request_id = :request_id"
                    ),
                    {
                        "request_id": request_id,
                        "policy_id": policy["policy_id"],
                        "policy_version": policy["version"],
                        "policy_title": policy["title"],
                        "policy_text": policy["text"],
                        "policy_citation": policy["citation"],
                        "body": body,
                        "private_notes": private_notes,
                        "actor_id": principal.actor_id.strip(),
                        "display_name": principal.display_name.strip(),
                        "drafted_at": now,
                        "revision": revision,
                    },
                )
        return self.get_workpaper(principal, request_id)

    # -- approval and delivery -------------------------------------------
    def approve_reply(
        self, principal: UtilityPrincipal, request_id: str, expected_revision: int
    ) -> dict:
        _authorize(principal)
        reply_id = str(uuid.uuid4())
        idempotency_key = str(uuid.uuid4())
        event_id = str(uuid.uuid4())
        now = _now()
        with self.engine.begin() as conn:
            request = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_requests "
                        "WHERE request_id = :request_id FOR UPDATE"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
            workpaper = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_workpapers "
                        "WHERE request_id = :request_id FOR UPDATE"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
            if request is None or workpaper is None:
                raise ValueError("workpaper not found")
            if workpaper["resident_id"] != request["resident_id"]:
                raise ValueError("request resident changed")
            if workpaper["status"] != "draft":
                raise ValueError("workpaper is already approved or delivered")
            if expected_revision != workpaper["revision"]:
                raise ValueError("stale approval revision")
            policy = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_policies "
                        "WHERE policy_id = :policy_id AND version = :version"
                    ),
                    {
                        "policy_id": workpaper["policy_id"],
                        "version": workpaper["policy_version"],
                    },
                )
                .mappings()
                .first()
            )
            if policy is None or not bool(policy["approved"]):
                raise ValueError("approved policy version not found")
            if (
                policy["title"] != workpaper["policy_title"]
                or policy["text"] != workpaper["policy_text"]
                or policy["citation"] != workpaper["policy_citation"]
            ):
                raise ValueError("policy snapshot no longer matches approved version")
            body = workpaper["body"]
            citation = workpaper["policy_citation"]

            core = self._source_repository(conn)
            source = core.save_revision(
                self.scope_id,
                request_id,
                {
                    "request_id": request_id,
                    "resident_id": request["resident_id"],
                    "body": body,
                    "citation": citation,
                    "policy_id": policy["policy_id"],
                    "policy_version": policy["version"],
                    "policy_title": policy["title"],
                    "policy_text": policy["text"],
                    "policy_citation": policy["citation"],
                    "drafted_by_actor_id": workpaper["drafted_by_actor_id"],
                    "drafted_by_display_name": workpaper[
                        "drafted_by_display_name"
                    ],
                    "approved_by_actor_id": principal.actor_id.strip(),
                    "approved_by_display_name": principal.display_name.strip(),
                },
                author_id=workpaper["drafted_by_actor_id"],
                author_name=workpaper["drafted_by_display_name"],
                public={"body": body, "citation": citation},
            )
            core.approve(
                self.scope_id,
                request_id,
                source["revision"],
                actor_id=principal.actor_id.strip(),
                actor_name=principal.display_name.strip(),
                sha256=source["sha256"],
            )
            conn.execute(
                text(
                    "UPDATE utility_workpapers SET status = 'approved', "
                    "revision = :revision, approved_body = :body, "
                    "approved_citation = :citation, "
                    "approved_policy_id = :policy_id, "
                    "approved_policy_version = :policy_version, "
                    "approved_policy_title = :policy_title, "
                    "approved_policy_text = :policy_text, "
                    "approved_by_actor_id = :actor_id, "
                    "approved_by_display_name = :display_name, "
                    "approved_at = :approved_at, reply_id = :reply_id, "
                    "idempotency_key = :idempotency_key, "
                    "approval_event_id = :event_id, "
                    "source_identifier = :source_identifier, "
                    "source_revision = :source_revision "
                    "WHERE request_id = :request_id"
                ),
                {
                    "revision": workpaper["revision"] + 1,
                    "body": body,
                    "citation": citation,
                    "policy_id": policy["policy_id"],
                    "policy_version": policy["version"],
                    "policy_title": policy["title"],
                    "policy_text": policy["text"],
                    "actor_id": principal.actor_id.strip(),
                    "display_name": principal.display_name.strip(),
                    "approved_at": now,
                    "reply_id": reply_id,
                    "idempotency_key": idempotency_key,
                    "event_id": event_id,
                    "source_identifier": request_id,
                    "source_revision": source["revision"],
                    "request_id": request_id,
                },
            )
            conn.execute(
                text(
                    "INSERT INTO utility_approval_events "
                    "(event_id, request_id, resident_id, reply_id, idempotency_key, "
                    " policy_id, policy_version, policy_title, policy_text, "
                    " policy_citation, body, citation, drafted_by_actor_id, "
                    " drafted_by_display_name, approved_by_actor_id, "
                    " approved_by_display_name, revision, approved_at) "
                    "VALUES (:event_id, :request_id, :resident_id, :reply_id, "
                    " :idempotency_key, :policy_id, :policy_version, :policy_title, "
                    " :policy_text, :policy_citation, :body, :citation, "
                    " :drafted_by_actor_id, :drafted_by_display_name, "
                    " :approved_by_actor_id, :approved_by_display_name, "
                    " :revision, :approved_at)"
                ),
                {
                    "event_id": event_id,
                    "request_id": request_id,
                    "resident_id": request["resident_id"],
                    "reply_id": reply_id,
                    "idempotency_key": idempotency_key,
                    "policy_id": policy["policy_id"],
                    "policy_version": policy["version"],
                    "policy_title": policy["title"],
                    "policy_text": policy["text"],
                    "policy_citation": policy["citation"],
                    "body": body,
                    "citation": citation,
                    "drafted_by_actor_id": workpaper["drafted_by_actor_id"],
                    "drafted_by_display_name": workpaper[
                        "drafted_by_display_name"
                    ],
                    "approved_by_actor_id": principal.actor_id.strip(),
                    "approved_by_display_name": principal.display_name.strip(),
                    "revision": workpaper["revision"] + 1,
                    "approved_at": now,
                },
            )
            handoff = self._handoff_store(conn).enqueue(
                self.scope_id,
                source_id=request_id,
                source_revision=source["revision"],
                approval_ref=event_id,
                correlation_id=reply_id,
                idempotency_key=idempotency_key,
                payload=_handoff_payload(request_id, reply_id, body, citation),
            )
            conn.execute(
                text(
                    "UPDATE utility_workpapers SET handoff_id = :handoff_id "
                    "WHERE request_id = :request_id"
                ),
                {"handoff_id": handoff["handoff_id"], "request_id": request_id},
            )
        return self._finish_delivery(principal, request_id, reply_id)

    def retry_reply(
        self, principal: UtilityPrincipal, request_id: str
    ) -> dict:
        _authorize(principal)
        with self.engine.begin() as conn:
            workpaper = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_workpapers "
                        "WHERE request_id = :request_id"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
        if workpaper is None or workpaper["handoff_id"] is None:
            raise ValueError("no approved reply to retry")
        handoff = self._handoff(workpaper["handoff_id"])
        if handoff["status"] == "delivered":
            return {
                "status": "delivered",
                "delivered": True,
                "receipt": _durable_receipt(handoff["receipt"]["receipt"]),
                "error": None,
                "workpaper": self.get_workpaper(principal, request_id),
            }
        if workpaper["status"] != "approved":
            raise ValueError("workpaper has no pending approved reply")
        return self._finish_delivery(principal, request_id, workpaper["reply_id"])

    def _finish_delivery(
        self, principal: UtilityPrincipal, request_id: str, reply_id: str
    ) -> dict:
        try:
            receipt = self._deliver(principal, reply_id)
            error = None
        except Exception as exc:  # noqa: BLE001 - preserve approved outbox
            # Deliberately broad: the approval/handoff transaction is already
            # committed, so any host adapter transport error must leave the
            # durable reply pending and record the error instead of dropping it.
            self._record_error(reply_id, str(exc))
            receipt = None
            error = str(exc)
        workpaper = self.get_workpaper(principal, request_id)
        return {
            "status": workpaper["status"],
            "delivered": workpaper["status"] == "delivered",
            "receipt": receipt,
            "error": error,
            "workpaper": workpaper,
        }

    def _deliver(self, principal: UtilityPrincipal, reply_id: str) -> dict:
        with self.engine.begin() as conn:
            workpaper = (
                conn.execute(
                    text(
                        "SELECT w.request_id, w.resident_id, w.handoff_id, "
                        "w.source_identifier, w.source_revision "
                        "FROM utility_workpapers w "
                        "WHERE w.reply_id = :reply_id"
                    ),
                    {"reply_id": reply_id},
                )
                .mappings()
                .first()
            )
        if workpaper is None or workpaper["handoff_id"] is None:
            raise RuntimeError("approved outbox reply not found")
        handoff = self._handoff(workpaper["handoff_id"])
        if handoff["status"] == "delivered":
            return _durable_receipt(handoff["receipt"]["receipt"])

        request_id = workpaper["request_id"]
        fresh = self.bridge.read_request(principal, request_id)
        if not isinstance(fresh, dict):
            raise TypeError("bridge returned invalid request")
        if fresh.get("request_id") != request_id:
            raise RuntimeError("changed request identity rejected")
        if fresh.get("resident_id") != workpaper["resident_id"]:
            raise RuntimeError("changed request resident rejected")

        receipt = self.bridge.post_reply(
            principal,
            request_id,
            handoff["payload"]["body"],
            (handoff["payload"]["citation"],),
            handoff["idempotency_key"],
        )
        if not isinstance(receipt, dict):
            raise TypeError("bridge returned invalid receipt")
        for key in ("request_id", "comment_id", "idempotency_key", "revision"):
            if key not in receipt:
                raise RuntimeError(f"bridge receipt missing {key}")
        if receipt["request_id"] != request_id:
            raise RuntimeError("bridge receipt request mismatch")
        if receipt["idempotency_key"] != handoff["idempotency_key"]:
            raise RuntimeError("bridge receipt idempotency mismatch")
        if not receipt["comment_id"]:
            raise RuntimeError("bridge receipt comment_id is required")

        stored_receipt = {
            "request_id": receipt["request_id"],
            "comment_id": receipt["comment_id"],
            "idempotency_key": receipt["idempotency_key"],
            "revision": int(receipt["revision"]),
        }
        delivered_at = _now()
        with self.engine.begin() as conn:
            self._link_source(conn, workpaper)
            self._handoff_store(conn).mark_delivered(
                workpaper["handoff_id"], stored_receipt
            )
            conn.execute(
                text(
                    "UPDATE utility_workpapers SET status = 'delivered', "
                    "comment_id = :comment_id, delivered_at = :delivered_at, "
                    "last_error = NULL WHERE request_id = :request_id "
                    "AND status IN ('approved', 'delivered')"
                ),
                {
                    "comment_id": receipt["comment_id"],
                    "delivered_at": delivered_at,
                    "request_id": request_id,
                },
            )
            conn.execute(
                text(
                    "UPDATE utility_approval_events SET comment_id = :comment_id, "
                    "delivered_at = :delivered_at WHERE reply_id = :reply_id"
                ),
                {
                    "comment_id": receipt["comment_id"],
                    "delivered_at": delivered_at,
                    "reply_id": reply_id,
                },
            )
        return dict(receipt)

    def _link_source(self, connection: Connection, workpaper: Any) -> None:
        identifier = workpaper["source_identifier"]
        revision = workpaper["source_revision"]
        if identifier is None or revision is None:
            raise RuntimeError("approved reply has no source revision")
        existing = connection.execute(
            text(
                "SELECT 1 FROM townlight_core_source_links "
                "WHERE scope_id = :scope_id AND identifier = :identifier "
                "AND source_revision = :revision AND target_kind = :target_kind "
                "AND target_id = :target_id"
            ),
            {
                "scope_id": self.scope_id,
                "identifier": identifier,
                "revision": revision,
                "target_kind": REQUEST_TARGET_KIND,
                "target_id": workpaper["request_id"],
            },
        ).first()
        if existing is not None:
            return
        self._source_repository(connection).link(
            self.scope_id,
            identifier,
            revision,
            target_kind=REQUEST_TARGET_KIND,
            target_id=workpaper["request_id"],
        )

    def _record_error(self, reply_id: str, message: str) -> None:
        with self.engine.begin() as conn:
            conn.execute(
                text(
                    "UPDATE utility_workpapers SET last_error = :message "
                    "WHERE reply_id = :reply_id"
                ),
                {"message": message, "reply_id": reply_id},
            )

    # -- staff workpaper --------------------------------------------------
    def get_workpaper(
        self, principal: UtilityPrincipal, request_id: str
    ) -> dict:
        _authorize(principal)
        with self.engine.begin() as conn:
            row = (
                conn.execute(
                    text(
                        "SELECT * FROM utility_workpapers "
                        "WHERE request_id = :request_id"
                    ),
                    {"request_id": request_id},
                )
                .mappings()
                .first()
            )
        if row is None:
            raise ValueError("workpaper not found")
        return _workpaper_dict(row)


__all__ = [
    "REQUEST_TARGET_KIND",
    "SCOPE_ID",
    "UtilityWorkflowPgRepository",
    "ensure_utility_schema",
]
