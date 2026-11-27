> **Offline candidate 0.2.0 — not a release.** This repository contains an offline candidate beyond the parked v0.1.1 foundation. Staff can open an original 311 request about payment options, select an approved immutable city-policy version, save private notes and a draft, and approve one single cited reply with idempotent retries and a durable trace. Current evidence is local source plus real SQLite API evidence; physical PC, signed installation, and recovery remain pending. The v0.1.1 baseline paragraphs below are historical foundation, not current candidate capability. No website deployment or public release is claimed; use the [released Windows suite, current modules and acceptance limits](https://townlight.github.io/versions.html) for current suite installation.

<a id="civicutility"></a>

# Townlight Utilities

Townlight Utilities v0.1.1 ships the utility customer-service copilot foundation for Townlight: cited utility-policy Q&A, CSR-safe read-only account context, payment-arrangement draft support, service-request intake, optional database-backed account/service workpapers, FastAPI runtime, public sample UI, docs, tests, browser QA, and release gates.

It is not a utility billing system, payment processor, rate engine, shutoff/reconnect workflow, system of record, live LLM runtime, live billing connector, or Townlight 311 write-back integration.

Install:

```bash
python -m pip install -e ".[dev]"
python -m uvicorn civicutility.main:app --host 127.0.0.1 --port 8142
```

Current candidate dependency: `townlight-core==1.3.0.dev2`. The `/health` payload keeps the existing `civiccore_version` field name for compatibility.

Townlight Utilities v0.1.1 is pinned to `civiccore==0.3.0`.

Optional workpaper persistence is available with `CIVICUTILITY_WORKPAPER_DB_URL`. Set it to a SQLAlchemy database URL to store CSR-safe account snapshots and service-request intake drafts for later review. If unset, POST endpoints remain stateless and retrieval endpoints return an actionable setup message.

## License

Code: AGPL-3.0-only, with the TownLight Public Institution Exception for qualifying deployments. See [LICENSE](LICENSE) and [LICENSE-EXCEPTION.md](LICENSE-EXCEPTION.md).
Documentation: CC BY 4.0 ([LICENSE-DOCS](LICENSE-DOCS)).
