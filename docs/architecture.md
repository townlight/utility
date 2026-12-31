<a id="civicutility-architecture"></a>

# Townlight Utilities Architecture

Townlight Utilities v0.2.0 is a thin, deterministic FastAPI module over Townlight Core. It provides a safe customer-service copilot foundation without becoming a utility billing system.

![Townlight Utilities architecture](architecture-civicutility.svg)

## Shipped

- Utility policy answer drafts with citations.
- read-only account context for customer-service staff.
- Payment-arrangement draft language for staff review.
- Service-request intake payloads ready for Civic311/public works handoff.
- Public sample UI and release gates.

## Not Shipped

- Payment processing.
- Billing-system writes.
- Rate engine behavior.
- Shutoff or reconnect decisions.
- Live billing connectors.
- Live LLM calls.
- Townlight 311 write-back.

## Agent-Ready Standard v1.0 (unreleased `main`)

Townlight Utilities implements the ForkCommons Agent-Ready Standard v1.0 through `civicutility/agent_ready.py` and the shared `townlight_core.agent_ready` runtime (Townlight Core 1.3.0.dev5). Discovery (`/robots.txt`, `/llms.txt`, `/api/v1/public/openapi.json`), operator-managed public-agent policy and shared rate limit, scoped delegated Bearer tokens, the `POST /api/v1/agent/mcp` JSON-RPC endpoint (tool `utility_health`), and the persisted audit log are mounted around the existing FastAPI routes. The Windows 1.13.0.3 MSI remains Level 1 and ships Townlight Core 1.3.0.dev4.
