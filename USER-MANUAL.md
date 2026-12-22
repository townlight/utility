<a id="civicutility-user-manual"></a>

# Townlight Utilities User Manual

Townlight Utilities 0.2.0 is included in Townlight for Windows 1.13.0.2. The resident tracker and matching email carry the public reply and citation. Staff notes stay in the workpaper (a staff working document that is never published).

[Signed Windows beta 1.13.0.2](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.2) · [Download signed MSI](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.2/Townlight-Windows-x64-1.13.0.2.msi) · [Checksums](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.2/SHA256SUMS-Windows-1.13.0.2.txt) · [Acceptance](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.2/ACCEPTANCE-Windows-1.13.0.2.md) · [Townlight staff integration guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) · [Versions and modules](https://townlight.github.io/versions.html)

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight for Windows 1.13.0.2](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.2).

## Before you begin

Use an authorized staff account in Townlight Windows. A shared installation uses the Townlight staff host. Check configured module access and the resident portal before a publication or resident delivery.

## Cited policy replies on the original 311 request

1. An administrator registers the approved city policy and immutable version.
2. As the assigned clerk, open the original 311 request and select the applicable approved policy version.
3. Write the resident reply and save any private workpaper notes in their own field.
4. Review the citation and confirm approval. Check the original tracker for the cited reply and the corresponding notification.
5. If delivery is pending, reopen the original request and retry the same approved reply. The durable retry key preserves one tracker reply and matching notification.

Utilities works with city policy and an existing 311 case. Billing, account changes, payment processing, arrangement approval, and shutoff or reconnect decisions remain outside this workflow.

## Data and recovery

The shared Windows host keeps Utility workpapers in the shared PostgreSQL database when it is available; it is available in the Townlight for Windows 1.13.0.2 installation. On first start, existing data in `utilities.sqlite3` is copied once into PostgreSQL; the SQLite file stays unchanged. Follow the Suite backup instructions to preserve the full Data and configuration with writers stopped. After recovery, reopen the original IDs and compare the saved revisions and receipts.

## Windows 1.13.0.2 current release

Townlight for Windows 1.13.0.2 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.2) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.2/ACCEPTANCE-Windows-1.13.0.2.md).

Townlight for Windows 1.13.0.2 was tested on the exact signed installer: a fresh installation and upgrades from 1.10.0.1, 1.11.0.1, 1.12.0.1 and 1.13.0.1 passed, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

## Historical standalone helper setup

The Windows 1.13.0.2 installation is the path for city staff. These notes describe the historical v0.1.1 foundation. The Windows component depends on Townlight Core 1.3.0.dev4. The historical 0.1.1 foundation used civiccore 0.3.0.

Optional workpaper persistence is controlled by an IT host configuration setting. Use it only for read-only account snapshots for customer-service staff and service-request intake drafts. Townlight Utilities still does not write to billing systems, process payments, approve arrangements, dispatch crews, or write back to Townlight 311.

## Architecture

![Townlight Utilities architecture](docs/architecture-civicutility.svg)

Townlight Utilities is a module on top of Townlight Core. The module is at version 0.2.0; the historical 0.1.1 foundation was deterministic and local with optional workpaper persistence: no live billing connector, live LLM call, account write, payment processing, or Townlight 311 write-back is shipped.
