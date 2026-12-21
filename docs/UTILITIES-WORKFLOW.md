# Utilities Workflow

Utilities 0.2.0 is included in [Townlight for Windows 1.13.0.1](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.1). The `civicutility` package provides the durable workpaper and retry behavior. Follow the [Suite staff guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) for deployment and recovery.

## Source and API

Implementation: `civicutility/workflow.py`. Public API: `UtilityPrincipal`,
`UtilityPolicyVersion`, the host `RequestBridge` protocol, and
`UtilityWorkflowRepository(db_path, bridge)`. The repository owns its local
SQLite tables and does not import civiccore or write 311 storage.

## Trust and staff-only access

`UtilityPrincipal` is injected by the host after the host authenticates the
user; it is never read from request JSON, forms, or a resident-facing API.
Every public method authorizes it against the named staff roles
(`utilities-clerk`, `city-staff`, `local-admin`). There is no resident
workpaper accessor. The Windows suite owns authenticated API and UI behavior. The public tracker continues to enforce its existing request capability checks.

## Policy snapshots and private notes

Approved policy versions are immutable: identical re-registration is
idempotent and changed content conflicts. Each draft stores a full approved
policy snapshot, and approval revalidates that snapshot against the approved
version. Private staff notes stay in the local workpaper and never cross the
bridge; only the approved public body and citation are published.

## Durable approval and receipt trace

Approval transactionally persists the workpaper state, a stable reply id and
idempotency key, an outbox row, and an approval event. A bridge failure leaves
the approved outbox pending with its error recorded. Retry reuses the same
stable key and public content, so deduplication produces one comment and one
notification, and delivered retries return the durable receipt without another
bridge call.

## Bridge integration contract

`read_request(principal, request_id)` returns a dict with `request_id` and
`resident_id`. `post_reply(principal, request_id, body, citations,
idempotency_key)` returns a dict with `request_id`, `comment_id`,
`idempotency_key`, and `revision`; the workflow rejects missing or mismatched
identities and keys before marking delivery. The bridge `resident_id` field may
be an opaque existing 311 tracking reference and is never treated as a personal
identity or account id. No billing, payment, financial transaction, or account
state is read or written.

## Evidence and backup

Signed fresh hosted Windows installation of Townlight for Windows 1.13.0.1 passed for the Utilities, Library and Elections workflows, website publication, backup and recovery. Hosted upgrades from 1.10.0.1 and 1.12.0.1 passed (run 50713111776 for 1.12.0.1). An upgrade from 1.11.0.1 was not checked. After the strict runs, uninstall kept every city data file unchanged. Hosted tests use synthetic data and a test portal, not real city data. The Suite owns installed delivery and recovery evidence. Back up the authoritative host Data and configuration with writers stopped, then validate the original case and receipt after restore.
