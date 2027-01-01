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

Unreleased `main` depends on `townlight-core==1.3.0.dev7`; the Windows 1.13.0.3 MSI ships Townlight Utilities 0.2.0 with Townlight Core 1.3.0.dev4.

The historical Townlight Utilities v0.1.1 foundation is pinned to `civiccore==0.3.0`.

Optional workpaper persistence is available when IT configures a local workpaper database connection. It stores read-only account snapshots for customer-service staff and service-request intake drafts for later review. If unconfigured, POST endpoints remain stateless and retrieval endpoints return an actionable setup message.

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

## License

Code: Apache-2.0. See [LICENSE](LICENSE).
Documentation: CC BY 4.0 ([LICENSE-DOCS](LICENSE-DOCS)).
