<a id="civicutility-user-manual"></a>

# Townlight Utilities User Manual

Townlight Utilities 0.2.0 is included in Townlight for Windows 1.13.0.3. The resident tracker and matching email carry the public reply and citation. Staff notes stay in the workpaper (a staff working document that is never published).

[Signed Windows beta 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) · [Download signed MSI](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/Townlight-Windows-x64-1.13.0.3.msi) · [Checksums](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/SHA256SUMS-Windows-1.13.0.3.txt) · [Acceptance](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md) · [Townlight staff integration guide](https://github.com/townlight/townlight/blob/main/docs/windows-utilities-library-elections.md) · [Versions and modules](https://townlight.github.io/versions.html)

This module is released as part of the Townlight Windows suite. For the current release, see [Townlight for Windows 1.13.0.3](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3).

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

The shared Windows host keeps Utility workpapers in the shared PostgreSQL database when it is available; it is available in the Townlight for Windows 1.13.0.3 installation. On first start, existing data in `utilities.sqlite3` is copied once into PostgreSQL; the SQLite file stays unchanged. Follow the Suite backup instructions to preserve the full Data and configuration with writers stopped. After recovery, reopen the original IDs and compare the saved revisions and receipts.

## Windows 1.13.0.3 current release

Townlight for Windows 1.13.0.3 is the current signed public beta. See the [release notes](https://github.com/townlight/townlight/releases/tag/townlight-windows-v1.13.0.3) and [acceptance record](https://github.com/townlight/townlight/releases/download/townlight-windows-v1.13.0.3/ACCEPTANCE-Windows-1.13.0.3.md).

Townlight for Windows 1.13.0.3 was tested on the exact signed installer: a fresh installation and an upgrade from 1.13.0.2 passed in strict mode, and uninstall kept every city data file unchanged. These tests use synthetic data and a test portal, not real city data.

## Historical standalone helper setup

The Windows 1.13.0.3 installation is the path for city staff. These notes describe the historical v0.1.1 foundation. The Windows 1.13.0.3 component depends on Townlight Core 1.3.0.dev4; unreleased `main` pins Townlight Core 1.3.0.dev7. The historical 0.1.1 foundation used civiccore 0.3.0.

Optional workpaper persistence is controlled by an IT host configuration setting. Use it only for read-only account snapshots for customer-service staff and service-request intake drafts. Townlight Utilities still does not write to billing systems, process payments, approve arrangements, dispatch crews, or write back to Townlight 311.

## Architecture

![Townlight Utilities architecture](docs/architecture-civicutility.svg)

Townlight Utilities is a module on top of Townlight Core. The module is at version 0.2.0; the historical 0.1.1 foundation was deterministic and local with optional workpaper persistence: no live billing connector, live LLM call, account write, payment processing, or Townlight 311 write-back is shipped.

## Agent-Ready Standard v1.0

Townlight Utilities implements the [ForkCommons Agent-Ready Standard v1.0](https://github.com/forkcommons/.github/blob/main/docs/AGENT-READY-STANDARD.md) on unreleased `main` (Level 3). The Windows 1.13.0.3 MSI is Level 1: it ships Townlight Utilities 0.2.0 with Townlight Core 1.3.0.dev4 and does not include the discovery or delegated-agent endpoints.

### What this means in plain language

- Agents and crawlers can read a machine-readable map of the public surface (`/robots.txt`, `/llms.txt`, and `/api/v1/public/openapi.json`) when public agent access is on (the default).
- Public discovery and the two stateless public compute routes (`policy-answer` and `payment-arrangement-draft`) share one per-client rate limit and one operator OFF switch. Turning public agent access off returns `403 public_agents_disabled` on those shared public routes for human visitors too; `/health` and `/robots.txt` remain available.
- Delegated agents are off by default. An operator enables them and mints scoped Bearer tokens through the operator API; every authenticated MCP call except `ping` (which is only counted) is recorded in the bounded audit log and revocation takes effect immediately.
- The persisted workpaper routes (`account-context` and `service-request-intake`), the Agent Access controls, and API docs are blocked for agent tokens. All four persisted workpaper routes require the `X-CivicUtility-Staff-Key` staff key (`CIVICUTILITY_STAFF_API_KEY`) with `X-CivicUtility-Role: staff` (503 when the staff key is not configured; 403 when the role or key is missing or invalid).

### Technical surface (unreleased `main`)

| Endpoint | Purpose |
| :--- | :--- |
| `GET /health` | Liveness probe (`status`, `service`, `version`, `civiccore_version`); exempt from the public rate limit and OFF switch |
| `GET /robots.txt` | Crawler rules with `Content-Signal` matching active policy and `Allow` before `Disallow` |
| `GET /llms.txt` | Plain-Markdown overview, public routes, operator controls, and human-only gates |
| `GET /api/v1/public/openapi.json` | Filtered OpenAPI 3.1 schema containing only the public GET routes (`/health`, `/`, `/civicutility`) |
| `POST /api/v1/agent/mcp` | JSON-RPC 2.0 MCP endpoint (tool `utility_health`) for scoped `Authorization: Bearer tl_agent_...` tokens when delegated access is enabled |
| `/api/v1/agent/policy`, `/api/v1/agent/tokens`, `/api/v1/agent/audit` | Operator controls; require `X-CivicUtility-Staff-Key` (`CIVICUTILITY_STAFF_API_KEY`) with `X-CivicUtility-Role: staff` |

- Policy environment variables use the `CIVICUTILITY_` prefix (`CIVICUTILITY_PUBLIC_AGENTS_ENABLED`, `CIVICUTILITY_AI_TRAINING_ALLOWED`, `CIVICUTILITY_DELEGATED_AGENTS_ENABLED`, and the rate-limit environment variable documented in `docs/AGENT-API.md`). Invalid on/off values fail closed. An invalid rate limit uses 60.
- The Agent Access sidecar resolves to `CIVICUTILITY_AGENT_ACCESS_PATH`, `TOWNLIGHT_PROFILE_ROOT/agent-access/civicutility.json`, a per-process temporary file when `CIVICUTILITY_TESTING=1`, `%LOCALAPPDATA%\CivicSuite\agent-access\civicutility.json` on Windows, or `~/.local/state/townlight/agent-access/civicutility.json` on Linux/macOS.
- Persisted workpaper routes (`POST /api/v1/civicutility/account-context`, `GET /api/v1/civicutility/account-context/{snapshot_id}`, `POST /api/v1/civicutility/service-request-intake`, `GET /api/v1/civicutility/service-request-intake/{intake_id}`) require the `X-CivicUtility-Staff-Key` staff key (`CIVICUTILITY_STAFF_API_KEY`) with `X-CivicUtility-Role: staff` (503 when not configured; 403 when missing or invalid) and persist when `CIVICUTILITY_WORKPAPER_DB_URL` is configured; without persistence the POST routes are stateless (`snapshot_id: null` / `intake_id: null`) and the GET routes return `503`.
- Full API details are in [docs/AGENT-API.md](docs/AGENT-API.md).

### Architecture

```mermaid
flowchart LR
    Client[Browser, human visitor, or agent] --> Discovery[Discovery: robots.txt, llms.txt, public OpenAPI]
    Client --> Public[Public routes: /, /civicutility, policy-answer, payment-arrangement-draft]
    Client --> Workpaper[Persisted workpaper routes: account-context, service-request-intake]
    Client --> Operator[Operator controls: /api/v1/agent/policy, tokens, audit]
    Client --> MCP[Delegated MCP: POST /api/v1/agent/mcp]
    Discovery --> Policy[Public policy gate and shared rate limiter]
    Public --> Policy
    Policy --> Core[Townlight Core 1.3.0.dev7 agent_ready runtime]
    Workpaper --> HumanGate[Human-only gate: blocks delegated agent tokens; staff key required]
    Operator --> StaffKey[Staff-key operator auth]
    MCP --> Store[AgentAccessStore sidecar: civicutility.json]
```

The Windows 1.13.0.3 MSI (Level 1) ships the deterministic FastAPI module without the discovery, policy, or delegated-agent endpoints.
