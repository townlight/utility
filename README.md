<a id="civicutility"></a>

# Townlight Utilities

Townlight Utilities, in the Townlight for Windows public beta, helps town staff send cited payment-assistance replies on the original 311 case. [A Fork Commons project](https://forkcommons.org/townlight.html#shipping-now).

Townlight Utilities 0.2.0 is included in Townlight for Windows 1.13.0.3. The resident tracker and matching email carry the public reply and citation. Staff notes stay in the workpaper (a staff working document that is never published).

[Signed Windows beta 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) · [Download signed MSI](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/Townlight-Windows-x64-1.13.0.3.msi) · [Checksums](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/SHA256SUMS-Windows-1.13.0.3.txt) · [Acceptance](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md) · [Townlight staff integration guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) · [Versions and modules](https://townlight.github.io/versions.html)

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight for Windows 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3).

## Windows workflow

The administrator registers the approved immutable city policy version. The clerk opens the original 311 case, saves the draft and private notes, and approves the cited reply. The tracker and email carry the public text. Retry the same request.

Utilities works with city policy and an existing 311 case. Billing, account changes, payment processing, arrangement approval, and shutoff or reconnect decisions remain outside this workflow.

See the [user manual](USER-MANUAL.md) for the full procedure and recovery guidance.

## Windows 1.13.0.3 current release

Townlight for Windows 1.13.0.3 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md).

Townlight for Windows 1.13.0.3 was tested on the exact signed installer: a fresh installation and an upgrade from 1.13.0.2 passed in strict mode, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

## Historical standalone foundation

Townlight Utilities v0.1.1 ships the utility customer-service copilot foundation for Townlight: cited utility-policy Q&A, read-only account context for customer-service staff, payment-arrangement draft support, service-request intake, optional database-backed account and service notes, FastAPI runtime, public sample UI, docs, tests, browser QA, and release gates.

It is not a utility billing system, payment processor, rate engine, shutoff/reconnect workflow, system of record, live LLM runtime, live billing connector, or Townlight 311 write-back integration.

Developer setup (not needed for the Windows installer):

```bash
python -m pip install -e ".[dev]"
python -m uvicorn civicutility.main:app --host 127.0.0.1 --port 8142
```

Windows component dependency: `townlight-core==1.3.0.dev4`.

The historical Townlight Utilities v0.1.1 foundation is pinned to `civiccore==0.3.0`.

Optional workpaper persistence is available when IT configures a local workpaper database connection. It stores read-only account snapshots for customer-service staff and service-request intake drafts for later review. If unconfigured, POST endpoints remain stateless and retrieval endpoints return an actionable setup message.

## License

Code: Apache-2.0. See [LICENSE](LICENSE).
Documentation: CC BY 4.0 ([LICENSE-DOCS](LICENSE-DOCS)).
