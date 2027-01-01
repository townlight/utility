<a id="civicutility-agent-notes"></a>

# Townlight Utilities Agent Notes

Do not implement utility billing, payment processing, rate-engine behavior, account writes, shutoff/reconnect decisions, live LLM calls, live billing connectors, or Townlight 311 write-back in v0.1.1.

Use `civiccore==0.3.0` and do not import from Townlight Core placeholder packages.

## CHECK TESTS TWICE RULE (Scott, Dec 10 2026) - every project, every agent, every time

Check every test twice before you run it, dispatch it, or build on it. Every time. No exceptions.
- Check 1: re-read the test against the code it tests. At each step: what process is running, what state exists, what happened just before (stops, restarts, in-memory vs saved state, timing, machine load).
- Check 2: confirm it another way before spending CI time, a long run, or money: a local run, a fixture test, or a written step-by-step trace.
- Only then run it. In your report, say what each check covered.
- Why: bad tests cost Scott time, usage, effort and money (Dec 10 2026: two rounds of hour-long CI exit runs failed only because of test mistakes a careful trace would have caught).
- Put this rule in every brief, handoff and prompt that you give to another agent.

## Agent-Ready Standard v1.0

- `civicutility/agent_ready.py` mounts the ForkCommons Agent-Ready Standard v1.0 runtime from `townlight_core.agent_ready`; keep public routes, excluded workpaper routes, and `PUBLIC_ROUTES` in sync with `docs/AGENT-API.md` and `docs/llms.txt`.
- The persisted workpaper routes (`account-context`, `service-request-intake`) are blocked for delegated agent tokens and require the `X-CivicUtility-Staff-Key` staff key (`CIVICUTILITY_STAFF_API_KEY`) with `X-CivicUtility-Role: staff` (503 when unconfigured; 403 when missing or invalid).
- Verify with `pytest -q`, `ruff check .`, `scripts/check-civiccore-placeholder-imports.py`, `scripts/verify-docs.sh`, `scripts/verify-release.sh`, and `agent_check.py verify-manifest install-manifest.json`.
