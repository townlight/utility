"""Copy a Utilities SQLite workflow store into Core's shared PostgreSQL tables.

``migrate(sqlite_path, engine)`` reads the old ``utilities.sqlite3`` store with
a read-only connection and writes:

* policies, request links, workpapers and the approval-event ledger into
  Utilities' ``utility_`` companion tables;
* every approval event into Core's ``source_approval`` tables under
  ``scope_id="utilities"`` (one source item per request, one revision and one
  approval per event, plus a publication link for delivered replies);
* every outbox row into Core's ``handoff`` tables, keeping the same
  ``reply_id`` (as ``correlation_id``) and ``idempotency_key``.  Delivered rows
  also carry their durable receipt.

The copy is idempotent: every row is inserted under its natural key with
``ON CONFLICT DO NOTHING`` (or through Core's idempotent handoff enqueue), so a
second run adds nothing and reports zero inserts.  The SQLite file is opened in
read-only mode and is never written.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path
from typing import Any

from sqlalchemy import text
from sqlalchemy.engine import Engine

from townlight_core.handoff import HandoffStore
from townlight_core.source_approval import canonical_json, canonical_sha256

from civicutility.workflow_pg import (
    REQUEST_TARGET_KIND,
    SCOPE_ID,
    _handoff_payload,
    ensure_utility_schema,
)

_COUNTS = ("policies", "requests", "workpapers", "approval_events", "handoffs", "receipts")


def _read(sqlite_path: Path, query: str) -> list[sqlite3.Row]:
    uri = sqlite_path.resolve().as_uri() + "?mode=ro"
    connection = sqlite3.connect(uri, uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return connection.execute(query).fetchall()
    finally:
        connection.close()


def _source_content(event: sqlite3.Row) -> dict[str, Any]:
    return {
        "request_id": event["request_id"],
        "resident_id": event["resident_id"],
        "body": event["body"],
        "citation": event["citation"],
        "policy_id": event["policy_id"],
        "policy_version": int(event["policy_version"]),
        "policy_title": event["policy_title"],
        "policy_text": event["policy_text"],
        "policy_citation": event["policy_citation"],
        "drafted_by_actor_id": event["drafted_by_actor_id"],
        "drafted_by_display_name": event["drafted_by_display_name"],
        "approved_by_actor_id": event["approved_by_actor_id"],
        "approved_by_display_name": event["approved_by_display_name"],
    }


def _count_scope(connection: Any, table: str) -> int:
    return connection.execute(
        text(f"SELECT COUNT(*) FROM {table} WHERE scope_id = :scope_id"),
        {"scope_id": SCOPE_ID},
    ).scalar_one()


def migrate(sqlite_path: str | Path, engine: Engine) -> dict[str, Any]:
    """Copy one Utilities SQLite workflow store into Core's PostgreSQL tables."""
    path = Path(sqlite_path)
    if not path.is_file():
        raise FileNotFoundError(f"SQLite workflow store not found: {path}")
    if not isinstance(engine, Engine):
        raise TypeError("engine must be a SQLAlchemy Engine")

    policies = _read(path, "SELECT * FROM policies ORDER BY policy_id, version")
    requests = _read(path, "SELECT * FROM requests ORDER BY opened_at, request_id")
    workpapers = _read(path, "SELECT * FROM workpapers ORDER BY drafted_at, request_id")
    events = _read(
        path,
        "SELECT * FROM approval_events ORDER BY request_id, approved_at, event_id",
    )
    outbox = _read(path, "SELECT * FROM outbox ORDER BY created_at, reply_id")

    ensure_utility_schema(engine)
    inserted = dict.fromkeys(_COUNTS, 0)

    # Number source revisions per request in approval order, and remember the
    # revision and approval event that each reply id was approved under.
    source_revisions: dict[str, int] = {}
    reply_sources: dict[str, dict[str, Any]] = {}
    next_revision: dict[str, int] = {}
    for event in events:
        request_id = event["request_id"]
        revision = next_revision.get(request_id, 0) + 1
        next_revision[request_id] = revision
        source_revisions[request_id] = revision
        reply_sources[event["reply_id"]] = {
            "event_id": event["event_id"],
            "identifier": request_id,
            "revision": revision,
            "sha256": canonical_sha256(_source_content(event)),
            "delivered": event["delivered_at"] is not None,
        }

    outbox_by_request = {row["request_id"]: row for row in outbox}

    with engine.begin() as connection:
        for policy in policies:
            result = connection.execute(
                text(
                    "INSERT INTO utility_policies "
                    "(policy_id, version, title, text, citation, approved) "
                    "VALUES (:policy_id, :version, :title, :text, :citation, :approved) "
                    "ON CONFLICT (policy_id, version) DO NOTHING"
                ),
                {
                    "policy_id": policy["policy_id"],
                    "version": int(policy["version"]),
                    "title": policy["title"],
                    "text": policy["text"],
                    "citation": policy["citation"],
                    "approved": bool(policy["approved"]),
                },
            )
            inserted["policies"] += result.rowcount

        for request in requests:
            result = connection.execute(
                text(
                    "INSERT INTO utility_requests "
                    "(request_id, resident_id, opened_by_actor_id, "
                    " opened_by_display_name, opened_at) "
                    "VALUES (:request_id, :resident_id, :actor_id, :display_name, :opened_at) "
                    "ON CONFLICT (request_id) DO NOTHING"
                ),
                {
                    "request_id": request["request_id"],
                    "resident_id": request["resident_id"],
                    "actor_id": request["opened_by_actor_id"],
                    "display_name": request["opened_by_display_name"],
                    "opened_at": request["opened_at"],
                },
            )
            inserted["requests"] += result.rowcount

        for workpaper in workpapers:
            outbox_row = outbox_by_request.get(workpaper["request_id"])
            source = reply_sources.get(workpaper["reply_id"])
            result = connection.execute(
                text(
                    "INSERT INTO utility_workpapers "
                    "(request_id, resident_id, policy_id, policy_version, "
                    " policy_title, policy_text, policy_citation, body, "
                    " private_notes, drafted_by_actor_id, drafted_by_display_name, "
                    " drafted_at, revision, status, approved_body, approved_citation, "
                    " approved_policy_id, approved_policy_version, approved_policy_title, "
                    " approved_policy_text, approved_by_actor_id, "
                    " approved_by_display_name, approved_at, reply_id, idempotency_key, "
                    " comment_id, delivered_at, approval_event_id, "
                    " source_identifier, source_revision, last_error) "
                    "VALUES (:request_id, :resident_id, :policy_id, :policy_version, "
                    " :policy_title, :policy_text, :policy_citation, :body, "
                    " :private_notes, :drafted_by_actor_id, :drafted_by_display_name, "
                    " :drafted_at, :revision, :status, :approved_body, :approved_citation, "
                    " :approved_policy_id, :approved_policy_version, :approved_policy_title, "
                    " :approved_policy_text, :approved_by_actor_id, "
                    " :approved_by_display_name, :approved_at, :reply_id, :idempotency_key, "
                    " :comment_id, :delivered_at, :approval_event_id, "
                    " :source_identifier, :source_revision, :last_error) "
                    "ON CONFLICT (request_id) DO NOTHING"
                ),
                {
                    "request_id": workpaper["request_id"],
                    "resident_id": workpaper["resident_id"],
                    "policy_id": workpaper["policy_id"],
                    "policy_version": int(workpaper["policy_version"]),
                    "policy_title": workpaper["policy_title"],
                    "policy_text": workpaper["policy_text"],
                    "policy_citation": workpaper["policy_citation"],
                    "body": workpaper["body"],
                    "private_notes": workpaper["private_notes"],
                    "drafted_by_actor_id": workpaper["drafted_by_actor_id"],
                    "drafted_by_display_name": workpaper[
                        "drafted_by_display_name"
                    ],
                    "drafted_at": workpaper["drafted_at"],
                    "revision": int(workpaper["revision"]),
                    "status": workpaper["status"],
                    "approved_body": workpaper["approved_body"],
                    "approved_citation": workpaper["approved_citation"],
                    "approved_policy_id": workpaper["approved_policy_id"],
                    "approved_policy_version": workpaper["approved_policy_version"],
                    "approved_policy_title": workpaper["approved_policy_title"],
                    "approved_policy_text": workpaper["approved_policy_text"],
                    "approved_by_actor_id": workpaper["approved_by_actor_id"],
                    "approved_by_display_name": workpaper[
                        "approved_by_display_name"
                    ],
                    "approved_at": workpaper["approved_at"],
                    "reply_id": workpaper["reply_id"],
                    "idempotency_key": workpaper["idempotency_key"],
                    "comment_id": workpaper["comment_id"],
                    "delivered_at": workpaper["delivered_at"],
                    "approval_event_id": workpaper["approval_event_id"],
                    "source_identifier": (
                        source["identifier"] if source is not None else None
                    ),
                    "source_revision": (
                        source["revision"] if source is not None else None
                    ),
                    "last_error": (
                        outbox_row["last_error"] if outbox_row is not None else None
                    ),
                },
            )
            inserted["workpapers"] += result.rowcount

        for event in events:
            result = connection.execute(
                text(
                    "INSERT INTO utility_approval_events "
                    "(event_id, request_id, resident_id, reply_id, idempotency_key, "
                    " policy_id, policy_version, policy_title, policy_text, "
                    " policy_citation, body, citation, drafted_by_actor_id, "
                    " drafted_by_display_name, approved_by_actor_id, "
                    " approved_by_display_name, revision, approved_at, comment_id, "
                    " delivered_at) "
                    "VALUES (:event_id, :request_id, :resident_id, :reply_id, "
                    " :idempotency_key, :policy_id, :policy_version, :policy_title, "
                    " :policy_text, :policy_citation, :body, :citation, "
                    " :drafted_by_actor_id, :drafted_by_display_name, "
                    " :approved_by_actor_id, :approved_by_display_name, :revision, "
                    " :approved_at, :comment_id, :delivered_at) "
                    "ON CONFLICT (event_id) DO NOTHING"
                ),
                {
                    "event_id": event["event_id"],
                    "request_id": event["request_id"],
                    "resident_id": event["resident_id"],
                    "reply_id": event["reply_id"],
                    "idempotency_key": event["idempotency_key"],
                    "policy_id": event["policy_id"],
                    "policy_version": int(event["policy_version"]),
                    "policy_title": event["policy_title"],
                    "policy_text": event["policy_text"],
                    "policy_citation": event["policy_citation"],
                    "body": event["body"],
                    "citation": event["citation"],
                    "drafted_by_actor_id": event["drafted_by_actor_id"],
                    "drafted_by_display_name": event["drafted_by_display_name"],
                    "approved_by_actor_id": event["approved_by_actor_id"],
                    "approved_by_display_name": event[
                        "approved_by_display_name"
                    ],
                    "revision": int(event["revision"]),
                    "approved_at": event["approved_at"],
                    "comment_id": event["comment_id"],
                    "delivered_at": event["delivered_at"],
                },
            )
            inserted["approval_events"] += result.rowcount

        # Core source_approval rows: items, revisions, approvals and links.
        for request_id, current in source_revisions.items():
            connection.execute(
                text(
                    "INSERT INTO townlight_core_source_items "
                    "(scope_id, identifier, current_revision, created_at) "
                    "VALUES (:scope_id, :identifier, :current_revision, :created_at) "
                    "ON CONFLICT (scope_id, identifier) DO NOTHING"
                ),
                {
                    "scope_id": SCOPE_ID,
                    "identifier": request_id,
                    "current_revision": current,
                    "created_at": _first_event_time(events, request_id),
                },
            )
        for event in events:
            source = reply_sources[event["reply_id"]]
            content = _source_content(event)
            connection.execute(
                text(
                    "INSERT INTO townlight_core_source_revisions "
                    "(scope_id, identifier, revision, content_json, public_json, sha256, "
                    " author_id, author_name, created_at) "
                    "VALUES (:scope_id, :identifier, :revision, CAST(:content AS jsonb), "
                    " CAST(:public AS jsonb), :sha256, :author_id, :author_name, "
                    " :created_at) ON CONFLICT (scope_id, identifier, revision) DO NOTHING"
                ),
                {
                    "scope_id": SCOPE_ID,
                    "identifier": source["identifier"],
                    "revision": source["revision"],
                    "content": canonical_json(content),
                    "public": canonical_json(
                        {"body": event["body"], "citation": event["citation"]}
                    ),
                    "sha256": source["sha256"],
                    "author_id": event["drafted_by_actor_id"],
                    "author_name": event["drafted_by_display_name"],
                    "created_at": event["approved_at"],
                },
            )
            connection.execute(
                text(
                    "INSERT INTO townlight_core_source_approvals "
                    "(scope_id, identifier, revision, actor_id, actor_name, "
                    " approved_at, sha256) "
                    "VALUES (:scope_id, :identifier, :revision, :actor_id, :actor_name, "
                    " :approved_at, :sha256) "
                    "ON CONFLICT (scope_id, identifier, revision) DO NOTHING"
                ),
                {
                    "scope_id": SCOPE_ID,
                    "identifier": source["identifier"],
                    "revision": source["revision"],
                    "actor_id": event["approved_by_actor_id"],
                    "actor_name": event["approved_by_display_name"],
                    "approved_at": event["approved_at"],
                    "sha256": source["sha256"],
                },
            )
            if source["delivered"]:
                connection.execute(
                    text(
                        "INSERT INTO townlight_core_source_links "
                        "(scope_id, identifier, source_revision, target_kind, "
                        " target_id, created_at) "
                        "VALUES (:scope_id, :identifier, :revision, :target_kind, "
                        " :target_id, :created_at) "
                        "ON CONFLICT (scope_id, identifier, source_revision, "
                        "target_kind, target_id) DO NOTHING"
                    ),
                    {
                        "scope_id": SCOPE_ID,
                        "identifier": source["identifier"],
                        "revision": source["revision"],
                        "target_kind": REQUEST_TARGET_KIND,
                        "target_id": event["request_id"],
                        "created_at": event["delivered_at"],
                    },
                )

        # Core handoff rows: one per old outbox row, same reply id and key.
        handoffs_before = _count_scope(connection, "townlight_core_handoffs")
        receipts_before = _count_scope(
            connection, "townlight_core_handoff_receipts"
        )
        store = HandoffStore(connection)
        for row in outbox:
            source = reply_sources.get(row["reply_id"], {})
            handoff = store.enqueue(
                SCOPE_ID,
                source_id=row["request_id"],
                source_revision=int(source.get("revision", 1)),
                approval_ref=str(source.get("event_id", row["reply_id"])),
                correlation_id=row["reply_id"],
                idempotency_key=row["idempotency_key"],
                payload=_handoff_payload(
                    row["request_id"], row["reply_id"], row["body"], row["citation"]
                ),
            )
            if row["status"] == "delivered" and row["comment_id"] is not None:
                revision = row["receipt_revision"]
                store.mark_delivered(
                    handoff["handoff_id"],
                    {
                        "request_id": row["request_id"],
                        "comment_id": row["comment_id"],
                        "idempotency_key": row["idempotency_key"],
                        "revision": int(revision) if revision is not None else None,
                    },
                )
            connection.execute(
                text(
                    "UPDATE utility_workpapers SET handoff_id = :handoff_id, "
                    "last_error = CASE WHEN status = 'delivered' THEN NULL "
                    "ELSE :last_error END WHERE request_id = :request_id"
                ),
                {
                    "handoff_id": handoff["handoff_id"],
                    "last_error": row["last_error"],
                    "request_id": row["request_id"],
                },
            )
        inserted["handoffs"] = (
            _count_scope(connection, "townlight_core_handoffs") - handoffs_before
        )
        inserted["receipts"] = (
            _count_scope(connection, "townlight_core_handoff_receipts")
            - receipts_before
        )

    found = {
        "policies": len(policies),
        "requests": len(requests),
        "workpapers": len(workpapers),
        "approval_events": len(events),
        "handoffs": len(outbox),
        "receipts": sum(
            1
            for row in outbox
            if row["status"] == "delivered" and row["comment_id"] is not None
        ),
    }
    return {
        "scope_id": SCOPE_ID,
        "sqlite_path": str(path),
        "found": found,
        "inserted": inserted,
        "skipped": {key: found[key] - inserted[key] for key in found},
    }


def _first_event_time(events: list[sqlite3.Row], request_id: str) -> str:
    for event in events:
        if event["request_id"] == request_id:
            return event["approved_at"]
    raise ValueError(f"no approval event for request {request_id!r}")


__all__ = ["migrate"]
