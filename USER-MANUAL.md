<a id="civicutility-user-manual"></a>

# Townlight Utilities User Manual

Townlight Utilities 0.2.0 is included in Townlight for Windows 1.13.0.1. The resident tracker and matching email carry the public reply and citation. Staff working notes stay private.

[Signed Windows beta 1.13.0.1](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.1) · [Download signed MSI](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.1/Townlight-Windows-x64-1.13.0.1.msi) · [Checksums](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.1/SHA256SUMS-Windows-1.13.0.1.txt) · [Acceptance](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.1/ACCEPTANCE-Windows-1.13.0.1.md) · [Townlight staff integration guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) · [Versions and modules](https://townlight.github.io/versions.html)

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight for Windows 1.13.0.1](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.1).

## Before you begin

Use an authorized staff account in Townlight Windows. A shared installation uses the Townlight staff host. Check configured module access and the resident portal before a publication or resident delivery.

## Cited policy replies on the original 311 request

1. An administrator registers the approved city policy and immutable version.
2. As the assigned clerk, open the original 311 request and select the applicable approved policy version.
3. Write the resident reply and save any private staff working notes in their own field.
4. Review the citation and confirm approval. Check the original tracker for the cited reply and the corresponding notification.
5. If delivery is pending, reopen the original request and retry the same approved reply. The durable retry key preserves one tracker reply and matching notification.

Utilities works with city policy and an existing 311 case. Billing, account changes, payment processing, arrangement approval, and shutoff or reconnect decisions remain outside this workflow.

## Data and recovery

The shared Windows host keeps `utilities.sqlite3` in its authoritative data root. Follow the Suite backup instructions to preserve the full Data and configuration with writers stopped. After recovery, reopen the original IDs and compare the saved revisions and receipts.

## Windows 1.13.0.1 current release

Townlight for Windows 1.13.0.1 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.1) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.1/ACCEPTANCE-Windows-1.13.0.1.md).

Townlight for Windows 1.13.0.1 was tested on the exact signed installer: a fresh installation and upgrades from 1.10.0.1, 1.11.0.1 and 1.12.0.1 passed, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

## Historical standalone helper setup

Install with:

```bash
python -m pip install -e ".[dev]"
python -m uvicorn civicutility.main:app --host 127.0.0.1 --port 8142
```

The Windows component depends on `townlight-core==1.3.0.dev4`. The historical 0.1.1 foundation used `civiccore==0.3.0`. The `GET /health` response preserves the existing `civiccore_version` field name for compatibility.

Primary endpoints:

- `GET /health` - service and Townlight Core version.
- `GET /civicutility` - public sample UI.
- `POST /api/v1/civicutility/policy-answer` - cited policy answer draft.
- `POST /api/v1/civicutility/account-context` - read-only CSR-safe account context.
- `GET /api/v1/civicutility/account-context/{snapshot_id}` - persisted account context retrieval when configured.
- `POST /api/v1/civicutility/payment-arrangement-draft` - staff-review arrangement draft.
- `POST /api/v1/civicutility/service-request-intake` - Townlight 311 handoff-ready intake draft.
- `GET /api/v1/civicutility/service-request-intake/{intake_id}` - persisted service-request intake retrieval when configured.

Optional persistence is controlled by `CIVICUTILITY_WORKPAPER_DB_URL`. Use it only for CSR-safe account snapshots and service-request intake drafts. Townlight Utilities still does not write to billing systems, process payments, approve arrangements, dispatch crews, or write back to Townlight 311.

## Architecture

![Townlight Utilities architecture](docs/architecture-civicutility.svg)

Townlight Utilities is a module on top of Townlight Core. v0.1.1 is deterministic and local with optional staff-note persistence: no live billing connector, live LLM call, account write, payment processing, or Townlight 311 write-back is shipped.
