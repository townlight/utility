<a id="civicutility"></a>

# Townlight Utilities

Townlight Utilities 0.2.0 is included in Townlight Windows 1.12.0.1. The resident tracker and matching email carry the public reply and citation. Staff workpaper notes stay private.

[Signed Windows installer and acceptance](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.12.0.1) · [Townlight staff integration guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) · [Versions and modules](https://townlight.github.io/versions.html)

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight Windows 1.12.0.1](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.12.0.1).

## Windows workflow

The administrator registers the approved immutable city policy version. The clerk opens the original 311 case, saves the draft and private notes, and approves the cited reply. The tracker and email carry the public text. Retry the same request.

Utilities works with city policy and an existing 311 case. Billing, account changes, payment processing, arrangement approval, and shutoff or reconnect decisions remain outside this workflow.

See the [user manual](USER-MANUAL.md) for the full procedure and recovery guidance.

## Verification

Installed tests on two physical Windows PCs verified the cited 311 tracker reply, matching test email, and durable retry after a simulated missing acknowledgement.

## Historical standalone foundation

Townlight Utilities v0.1.1 ships the utility customer-service copilot foundation for Townlight: cited utility-policy Q&A, CSR-safe read-only account context, payment-arrangement draft support, service-request intake, optional database-backed account/service workpapers, FastAPI runtime, public sample UI, docs, tests, browser QA, and release gates.

It is not a utility billing system, payment processor, rate engine, shutoff/reconnect workflow, system of record, live LLM runtime, live billing connector, or Townlight 311 write-back integration.

Install:

```bash
python -m pip install -e ".[dev]"
python -m uvicorn civicutility.main:app --host 127.0.0.1 --port 8142
```

Windows component dependency: `townlight-core==1.3.0.dev4`. The `/health` payload keeps the existing `civiccore_version` field name for compatibility.

The historical Townlight Utilities v0.1.1 foundation is pinned to `civiccore==0.3.0`.

Optional workpaper persistence is available with `CIVICUTILITY_WORKPAPER_DB_URL`. Set it to a SQLAlchemy database URL to store CSR-safe account snapshots and service-request intake drafts for later review. If unset, POST endpoints remain stateless and retrieval endpoints return an actionable setup message.

## License

Code: Apache-2.0. See [LICENSE](LICENSE).
Documentation: CC BY 4.0 ([LICENSE-DOCS](LICENSE-DOCS)).
