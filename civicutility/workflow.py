"""Staff-only Utilities reply workflow backed by stdlib SQLite.

Trust boundary
--------------
``UtilityPrincipal`` is injected by the host after its own authentication.  It
is never accepted from request JSON, form input, or any resident-facing API.
Every public repository method authorizes that host-supplied principal before
touching SQLite or the bridge.  Only the named clerk roles ``utilities-clerk``,
``city-staff``, and ``local-admin`` are allowed; blank identities, resident
roles, and unknown roles raise ``PermissionError``.

Integration API
---------------
``UtilityWorkflowRepository(db_path, bridge)`` owns its local workflow tables
(no civiccore import).  The bridge is a host adapter implementing
``RequestBridge``: it reads an existing 311 request and posts a public reply.
The workflow never writes 311 storage and never synthesizes request state.

Public methods, all returning deterministic dictionaries:

* ``register_policy(principal, policy)`` -- register one immutable policy
  version; identical re-registration is idempotent, changed content conflicts.
* ``list_policies(principal)`` -- approved policies only.
* ``open_request(principal, request_id)`` -- read the existing request through
  the bridge and persist its request/resident link.
* ``save_draft(principal, request_id, policy_id, policy_version, body,
  private_notes, expected_revision=None)`` -- save a staff draft with a full
  immutable policy snapshot and optimistic local revision.
* ``approve_reply(principal, request_id, expected_revision)`` -- transactionally
  persist approval plus a stable outbox reply id/idempotency key, then publish
  only the approved body and citation through the bridge.  A bridge failure
  leaves the approved outbox pending.
* ``retry_reply(principal, request_id)`` -- reuse the same stable reply id,
  key, and public content.  Delivered replies return their durable receipt
  without another bridge call.
* ``get_workpaper(principal, request_id)`` -- staff-only workpaper including
  private notes and approval trace.

There is deliberately no resident workpaper accessor.  Private notes and
policy workpaper text never cross the bridge.  An external receipt proves that
the bridge accepted one public comment; tests with fake bridges cannot prove
that installed 311 notifications were actually delivered.  No billing,
payment, or account state is read or written here.
"""

from __future__ import annotations

import sqlite3
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Protocol

_ALLOWED_ROLES = frozenset({"utilities-clerk", "city-staff", "local-admin"})


@dataclass(frozen=True)
class UtilityPrincipal:
    """Host-injected staff identity.  Never construct this from user input."""

    actor_id: str
    display_name: str
    roles: frozenset[str]


@dataclass(frozen=True)
class UtilityPolicyVersion:
    """One exact policy version.  Approved versions are immutable."""

    policy_id: str
    version: int
    title: str
    text: str
    citation: str
    approved: bool


class RequestBridge(Protocol):
    """Host-owned 311 boundary; the workflow never writes 311 storage."""

    def read_request(self, principal: UtilityPrincipal, request_id: str) -> dict:
        """Return the existing request (at least request_id and resident_id)."""

    def post_reply(
        self,
        principal: UtilityPrincipal,
        request_id: str,
        body: str,
        citations: tuple[str, ...],
        idempotency_key: str,
    ) -> dict:
        """Atomically post/deduplicate one public reply and its notification."""


_SCHEMA = """
CREATE TABLE IF NOT EXISTS policies (
    policy_id TEXT NOT NULL,
    version INTEGER NOT NULL,
    title TEXT NOT NULL,
    text TEXT NOT NULL,
    citation TEXT NOT NULL,
    approved INTEGER NOT NULL,
    PRIMARY KEY (policy_id, version)
);
CREATE TABLE IF NOT EXISTS requests (
    request_id TEXT PRIMARY KEY,
    resident_id TEXT NOT NULL,
    opened_by_actor_id TEXT NOT NULL,
    opened_by_display_name TEXT NOT NULL,
    opened_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS workpapers (
    request_id TEXT PRIMARY KEY,
    resident_id TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    policy_version INTEGER NOT NULL,
    policy_title TEXT NOT NULL,
    policy_text TEXT NOT NULL,
    policy_citation TEXT NOT NULL,
    body TEXT NOT NULL,
    private_notes TEXT NOT NULL,
    drafted_by_actor_id TEXT NOT NULL,
    drafted_by_display_name TEXT NOT NULL,
    drafted_at TEXT NOT NULL,
    revision INTEGER NOT NULL,
    status TEXT NOT NULL,
    approved_body TEXT,
    approved_citation TEXT,
    approved_policy_id TEXT,
    approved_policy_version INTEGER,
    approved_policy_title TEXT,
    approved_policy_text TEXT,
    approved_by_actor_id TEXT,
    approved_by_display_name TEXT,
    approved_at TEXT,
    reply_id TEXT,
    idempotency_key TEXT,
    comment_id TEXT,
    delivered_at TEXT,
    approval_event_id TEXT
);
CREATE TABLE IF NOT EXISTS outbox (
    reply_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL UNIQUE,
    body TEXT NOT NULL,
    citation TEXT NOT NULL,
    idempotency_key TEXT NOT NULL UNIQUE,
    status TEXT NOT NULL,
    comment_id TEXT,
    receipt_revision INTEGER,
    created_at TEXT NOT NULL,
    delivered_at TEXT,
    last_error TEXT
);
CREATE TABLE IF NOT EXISTS approval_events (
    event_id TEXT PRIMARY KEY,
    request_id TEXT NOT NULL,
    resident_id TEXT NOT NULL,
    reply_id TEXT NOT NULL,
    idempotency_key TEXT NOT NULL,
    policy_id TEXT NOT NULL,
    policy_version INTEGER NOT NULL,
    policy_title TEXT NOT NULL,
    policy_text TEXT NOT NULL,
    policy_citation TEXT NOT NULL,
    body TEXT NOT NULL,
    citation TEXT NOT NULL,
    drafted_by_actor_id TEXT NOT NULL,
    drafted_by_display_name TEXT NOT NULL,
    approved_by_actor_id TEXT NOT NULL,
    approved_by_display_name TEXT NOT NULL,
    revision INTEGER NOT NULL,
    approved_at TEXT NOT NULL,
    comment_id TEXT,
    delivered_at TEXT
);
"""


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _authorize(principal: UtilityPrincipal) -> UtilityPrincipal:
    if not isinstance(principal, UtilityPrincipal):
        raise PermissionError("host-injected UtilityPrincipal required")
    actor_id = principal.actor_id
    display_name = principal.display_name
    if not isinstance(actor_id, str) or not actor_id.strip():
        raise PermissionError("blank actor_id denied")
    if not isinstance(display_name, str) or not display_name.strip():
        raise PermissionError("blank display_name denied")
    roles = frozenset(principal.roles or ())
    if not roles:
        raise PermissionError("no staff role")
    if "resident" in roles:
        raise PermissionError("resident role has no staff workpaper access")
    if not roles.issubset(_ALLOWED_ROLES):
        raise PermissionError("unauthorized role")
    return principal


def _policy_dict(row: sqlite3.Row) -> dict:
    return {
        "policy_id": row["policy_id"],
        "version": row["version"],
        "title": row["title"],
        "text": row["text"],
        "citation": row["citation"],
        "approved": bool(row["approved"]),
    }


class UtilityWorkflowRepository:
    """Durable local workflow tables and bridge delivery for Utilities replies."""

    def __init__(self, db_path: str, bridge: RequestBridge):
        self.db_path = db_path
        self.bridge = bridge
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db_path, timeout=30.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            yield conn
        finally:
            conn.close()

    def _begin(self, conn: sqlite3.Connection) -> None:
        conn.execute("BEGIN IMMEDIATE")

    # -- policies ---------------------------------------------------------

    def register_policy(
        self, principal: UtilityPrincipal, policy: UtilityPolicyVersion
    ) -> dict:
        _authorize(principal)
        if not isinstance(policy, UtilityPolicyVersion):
            raise TypeError("UtilityPolicyVersion required")
        policy_id = policy.policy_id.strip() if isinstance(policy.policy_id, str) else ""
        title = policy.title.strip() if isinstance(policy.title, str) else ""
        text = policy.text.strip() if isinstance(policy.text, str) else ""
        citation = (
            policy.citation.strip() if isinstance(policy.citation, str) else ""
        )
        if not policy_id or not title:
            raise ValueError("policy_id and title are required")
        if not isinstance(policy.version, int) or policy.version < 1:
            raise ValueError("policy version must be a positive integer")
        if not text:
            raise ValueError("public policy text is required")
        if not citation:
            raise ValueError("policy citation is required")
        with self._connect() as conn:
            self._begin(conn)
            existing = conn.execute(
                "SELECT * FROM policies WHERE policy_id = ? AND version = ?",
                (policy_id, policy.version),
            ).fetchone()
            if existing is not None:
                unchanged = (
                    existing["title"] == title
                    and existing["text"] == text
                    and existing["citation"] == citation
                    and bool(existing["approved"]) == bool(policy.approved)
                )
                if not unchanged:
                    conn.execute("ROLLBACK")
                    raise ValueError("immutable policy version conflict")
                conn.execute("COMMIT")
                return _policy_dict(existing)
            conn.execute(
                "INSERT INTO policies "
                "(policy_id, version, title, text, citation, approved) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (
                    policy_id,
                    policy.version,
                    title,
                    text,
                    citation,
                    1 if policy.approved else 0,
                ),
            )
            row = conn.execute(
                "SELECT * FROM policies WHERE policy_id = ? AND version = ?",
                (policy_id, policy.version),
            ).fetchone()
            conn.execute("COMMIT")
            return _policy_dict(row)

    def list_policies(self, principal: UtilityPrincipal) -> list[dict]:
        _authorize(principal)
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM policies WHERE approved = 1 "
                "ORDER BY policy_id, version"
            ).fetchall()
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
        with self._connect() as conn:
            self._begin(conn)
            existing = conn.execute(
                "SELECT * FROM requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if existing is not None:
                if existing["resident_id"] != resident_id:
                    conn.execute("ROLLBACK")
                    raise ValueError("request resident changed")
                conn.execute("COMMIT")
                return dict(existing)
            conn.execute(
                "INSERT INTO requests "
                "(request_id, resident_id, opened_by_actor_id, "
                " opened_by_display_name, opened_at) VALUES (?, ?, ?, ?, ?)",
                (
                    request_id,
                    resident_id,
                    principal.actor_id.strip(),
                    principal.display_name.strip(),
                    opened_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            conn.execute("COMMIT")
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
        with self._connect() as conn:
            self._begin(conn)
            request = conn.execute(
                "SELECT * FROM requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            if request is None:
                conn.execute("ROLLBACK")
                raise ValueError("request must be opened first")
            policy = conn.execute(
                "SELECT * FROM policies WHERE policy_id = ? AND version = ?",
                (policy_id, policy_version),
            ).fetchone()
            if policy is None:
                conn.execute("ROLLBACK")
                raise ValueError("approved policy version not found")
            if not bool(policy["approved"]):
                conn.execute("ROLLBACK")
                raise PermissionError("policy version is not approved")
            existing = conn.execute(
                "SELECT * FROM workpapers WHERE request_id = ?", (request_id,)
            ).fetchone()
            now = _now()
            snapshot = (
                policy["policy_id"],
                policy["version"],
                policy["title"],
                policy["text"],
                policy["citation"],
                body,
                private_notes,
                principal.actor_id.strip(),
                principal.display_name.strip(),
                now,
            )
            if existing is None:
                revision = 1
                conn.execute(
                    "INSERT INTO workpapers "
                    "(request_id, resident_id, policy_id, policy_version, "
                    " policy_title, policy_text, policy_citation, body, "
                    " private_notes, drafted_by_actor_id, "
                    " drafted_by_display_name, drafted_at, revision, status) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'draft')",
                    (request_id, request["resident_id"], *snapshot, revision),
                )
            else:
                if existing["status"] != "draft":
                    conn.execute("ROLLBACK")
                    raise ValueError("approved or delivered workpaper is immutable")
                if (
                    expected_revision is not None
                    and expected_revision != existing["revision"]
                ):
                    conn.execute("ROLLBACK")
                    raise ValueError("stale draft revision")
                if existing["resident_id"] != request["resident_id"]:
                    conn.execute("ROLLBACK")
                    raise ValueError("request resident changed")
                revision = existing["revision"] + 1
                conn.execute(
                    "UPDATE workpapers SET policy_id = ?, policy_version = ?, "
                    "policy_title = ?, policy_text = ?, policy_citation = ?, "
                    "body = ?, private_notes = ?, drafted_by_actor_id = ?, "
                    "drafted_by_display_name = ?, drafted_at = ?, revision = ? "
                    "WHERE request_id = ?",
                    (*snapshot, revision, request_id),
                )
            conn.execute("COMMIT")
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
        with self._connect() as conn:
            self._begin(conn)
            request = conn.execute(
                "SELECT * FROM requests WHERE request_id = ?", (request_id,)
            ).fetchone()
            workpaper = conn.execute(
                "SELECT * FROM workpapers WHERE request_id = ?", (request_id,)
            ).fetchone()
            if request is None or workpaper is None:
                conn.execute("ROLLBACK")
                raise ValueError("workpaper not found")
            if workpaper["resident_id"] != request["resident_id"]:
                conn.execute("ROLLBACK")
                raise ValueError("request resident changed")
            if workpaper["status"] != "draft":
                conn.execute("ROLLBACK")
                raise ValueError("workpaper is already approved or delivered")
            if expected_revision != workpaper["revision"]:
                conn.execute("ROLLBACK")
                raise ValueError("stale approval revision")
            policy = conn.execute(
                "SELECT * FROM policies WHERE policy_id = ? AND version = ?",
                (workpaper["policy_id"], workpaper["policy_version"]),
            ).fetchone()
            if policy is None or not bool(policy["approved"]):
                conn.execute("ROLLBACK")
                raise ValueError("approved policy version not found")
            if (
                policy["title"] != workpaper["policy_title"]
                or policy["text"] != workpaper["policy_text"]
                or policy["citation"] != workpaper["policy_citation"]
            ):
                conn.execute("ROLLBACK")
                raise ValueError("policy snapshot no longer matches approved version")
            body = workpaper["body"]
            citation = workpaper["policy_citation"]
            conn.execute(
                "UPDATE workpapers SET status = 'approved', revision = ?, "
                "approved_body = ?, approved_citation = ?, "
                "approved_policy_id = ?, approved_policy_version = ?, "
                "approved_policy_title = ?, approved_policy_text = ?, "
                "approved_by_actor_id = ?, approved_by_display_name = ?, "
                "approved_at = ?, reply_id = ?, idempotency_key = ?, "
                "approval_event_id = ? WHERE request_id = ?",
                (
                    workpaper["revision"] + 1,
                    body,
                    citation,
                    policy["policy_id"],
                    policy["version"],
                    policy["title"],
                    policy["text"],
                    principal.actor_id.strip(),
                    principal.display_name.strip(),
                    now,
                    reply_id,
                    idempotency_key,
                    event_id,
                    request_id,
                ),
            )
            conn.execute(
                "INSERT INTO outbox "
                "(reply_id, request_id, body, citation, idempotency_key, "
                " status, created_at) VALUES (?, ?, ?, ?, ?, 'pending', ?)",
                (reply_id, request_id, body, citation, idempotency_key, now),
            )
            conn.execute(
                "INSERT INTO approval_events "
                "(event_id, request_id, resident_id, reply_id, idempotency_key, "
                " policy_id, policy_version, policy_title, policy_text, "
                " policy_citation, body, citation, drafted_by_actor_id, "
                " drafted_by_display_name, approved_by_actor_id, "
                " approved_by_display_name, revision, approved_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    event_id,
                    request_id,
                    request["resident_id"],
                    reply_id,
                    idempotency_key,
                    policy["policy_id"],
                    policy["version"],
                    policy["title"],
                    policy["text"],
                    policy["citation"],
                    body,
                    citation,
                    workpaper["drafted_by_actor_id"],
                    workpaper["drafted_by_display_name"],
                    principal.actor_id.strip(),
                    principal.display_name.strip(),
                    workpaper["revision"] + 1,
                    now,
                ),
            )
            conn.execute("COMMIT")
        return self._finish_delivery(principal, request_id, reply_id)

    def retry_reply(
        self, principal: UtilityPrincipal, request_id: str
    ) -> dict:
        _authorize(principal)
        with self._connect() as conn:
            workpaper = conn.execute(
                "SELECT * FROM workpapers WHERE request_id = ?", (request_id,)
            ).fetchone()
            outbox = conn.execute(
                "SELECT * FROM outbox WHERE request_id = ?", (request_id,)
            ).fetchone()
        if workpaper is None or outbox is None:
            raise ValueError("no approved reply to retry")
        if outbox["status"] == "delivered":
            return {
                "status": "delivered",
                "delivered": True,
                "receipt": self._durable_receipt(outbox),
                "error": None,
                "workpaper": self.get_workpaper(principal, request_id),
            }
        if workpaper["status"] != "approved":
            raise ValueError("workpaper has no pending approved reply")
        return self._finish_delivery(principal, request_id, outbox["reply_id"])

    def _finish_delivery(
        self, principal: UtilityPrincipal, request_id: str, reply_id: str
    ) -> dict:
        try:
            receipt = self._deliver(principal, reply_id)
            error = None
        except Exception as exc:  # noqa: BLE001 - preserve approved outbox
            # Deliberately broad: the approval/outbox transaction is already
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
        with self._connect() as conn:
            outbox = conn.execute(
                "SELECT o.*, w.resident_id FROM outbox o "
                "JOIN workpapers w ON w.request_id = o.request_id "
                "WHERE o.reply_id = ?",
                (reply_id,),
            ).fetchone()
        if outbox is None:
            raise RuntimeError("approved outbox reply not found")
        if outbox["status"] == "delivered":
            return self._durable_receipt(outbox)

        request_id = outbox["request_id"]
        fresh = self.bridge.read_request(principal, request_id)
        if not isinstance(fresh, dict):
            raise TypeError("bridge returned invalid request")
        if fresh.get("request_id") != request_id:
            raise RuntimeError("changed request identity rejected")
        if fresh.get("resident_id") != outbox["resident_id"]:
            raise RuntimeError("changed request resident rejected")

        receipt = self.bridge.post_reply(
            principal,
            request_id,
            outbox["body"],
            (outbox["citation"],),
            outbox["idempotency_key"],
        )
        if not isinstance(receipt, dict):
            raise TypeError("bridge returned invalid receipt")
        for key in ("request_id", "comment_id", "idempotency_key", "revision"):
            if key not in receipt:
                raise RuntimeError(f"bridge receipt missing {key}")
        if receipt["request_id"] != request_id:
            raise RuntimeError("bridge receipt request mismatch")
        if receipt["idempotency_key"] != outbox["idempotency_key"]:
            raise RuntimeError("bridge receipt idempotency mismatch")
        if not receipt["comment_id"]:
            raise RuntimeError("bridge receipt comment_id is required")

        delivered_at = _now()
        with self._connect() as conn:
            self._begin(conn)
            conn.execute(
                "UPDATE workpapers SET status = 'delivered', comment_id = ?, "
                "delivered_at = ? WHERE request_id = ? "
                "AND status IN ('approved', 'delivered')",
                (receipt["comment_id"], delivered_at, request_id),
            )
            conn.execute(
                "UPDATE outbox SET status = 'delivered', comment_id = ?, "
                "receipt_revision = ?, delivered_at = ?, last_error = NULL "
                "WHERE reply_id = ?",
                (
                    receipt["comment_id"],
                    int(receipt["revision"]),
                    delivered_at,
                    reply_id,
                ),
            )
            conn.execute(
                "UPDATE approval_events SET comment_id = ?, delivered_at = ? "
                "WHERE reply_id = ?",
                (receipt["comment_id"], delivered_at, reply_id),
            )
            conn.execute("COMMIT")
        return dict(receipt)

    def _record_error(self, reply_id: str, message: str) -> None:
        with self._connect() as conn:
            self._begin(conn)
            conn.execute(
                "UPDATE outbox SET last_error = ? WHERE reply_id = ?",
                (message, reply_id),
            )
            conn.execute("COMMIT")

    @staticmethod
    def _durable_receipt(outbox: sqlite3.Row) -> dict:
        return {
            "request_id": outbox["request_id"],
            "comment_id": outbox["comment_id"],
            "idempotency_key": outbox["idempotency_key"],
            "revision": outbox["receipt_revision"],
        }

    # -- staff workpaper --------------------------------------------------

    def get_workpaper(
        self, principal: UtilityPrincipal, request_id: str
    ) -> dict:
        _authorize(principal)
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM workpapers WHERE request_id = ?", (request_id,)
            ).fetchone()
        if row is None:
            raise ValueError("workpaper not found")
        approved = row["approved_body"] is not None
        return {
            "request_id": row["request_id"],
            "resident_id": row["resident_id"],
            "status": row["status"],
            "revision": row["revision"],
            "policy_id": (
                row["approved_policy_id"] if approved else row["policy_id"]
            ),
            "policy_version": (
                row["approved_policy_version"]
                if approved
                else row["policy_version"]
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
