# Utilities Workflow

Status: 0.2.0 offline candidate, beyond the parked v0.1.1 line. The package
version is a new candidate version, not a release. It adds no new
infrastructure and no public workpaper endpoint. Existing old runtime and
public sample endpoints remain historical foundation only.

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
workpaper accessor. The suite owns authenticated API/UI acceptance, so
different-resident public tracker isolation is not proven by this module.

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

## Evidence limits

Retry and timeout acceptance against the fake bridge is local evidence only;
it is not proof that installed 311 notifications were delivered. The suite owns
authenticated API/UI acceptance, actual 311 delivery, and two-PC/restart/recovery acceptance. When integrated, backup must copy this durable
SQLite database through the suite's existing backup mechanism; that integration
is not claimed here.
