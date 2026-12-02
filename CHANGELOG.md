# Changelog

## [0.2.0] - Townlight Windows 1.11.0.1

License note: versions already released keep the license they shipped with (AGPL-3.0-only); new versions are Apache-2.0 for code and CC BY 4.0 for documents.

- The administrator registers the approved immutable city policy version. The clerk opens the original 311 case, saves the draft and private notes, and approves the cited reply. The tracker and email carry the public text. Retry the same request.
- Utilities works with city policy and an existing 311 case. Billing, account changes, payment processing, arrangement approval, and shutoff or reconnect decisions remain outside this workflow.
- Installed tests on two physical Windows PCs verified the cited 311 tracker reply, matching test email, and durable retry after a simulated missing acknowledgement. See the [Suite release](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.11.0.1) for the exact signed installer and evidence.

## [0.1.1] - 2026-04-28

### Changed

- Dependency-alignment release: moved CivicUtility to `civiccore==0.3.0` while preserving the existing v0.1.0 runtime foundation behavior.
- Updated CI, verification gates, package metadata, docs, runtime tests, landing page, and public UI labels for the v0.1.1 release.
- Added optional SQLAlchemy-backed CSR-safe account context and service-request workpaper persistence behind `CIVICUTILITY_WORKPAPER_DB_URL`, with retrieval endpoints and actionable setup errors.

## [0.1.0] - 2026-04-27

### Added

- CivicUtility runtime foundation with FastAPI health, root, public UI, and deterministic API endpoints.
- Utility-policy Q&A, CSR-safe account context, payment-arrangement drafts, and service-request intake helpers.
- Professional docs, browser QA artifacts, GitHub community templates, placeholder-import gate, release gate, and package build.
