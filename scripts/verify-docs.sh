#!/usr/bin/env bash
set -euo pipefail
for file in README.md README.txt USER-MANUAL.md USER-MANUAL.txt CHANGELOG.md docs/index.html AGENTS.md MILESTONE_0_7_DONE.md; do
  if [[ ! -f "$file" ]]; then
    echo "VERIFY-DOCS: FAILED missing $file"
    exit 1
  fi
  for pattern in CivicElections civicelections CivicLegal civiclegal "0.1.1.dev0" "~=0.2" MIT; do
    if grep -Fq "$pattern" "$file"; then
      echo "VERIFY-DOCS: FAILED stale marker '$pattern' found in $file"
      exit 1
    fi
  done
done
for file in CONTRIBUTING.md LICENSE LICENSE-CODE LICENSE-DOCS SECURITY.md SUPPORT.md CODE_OF_CONDUCT.md docs/architecture.md docs/architecture-civicutility.svg docs/github-discussions-seed.md install-manifest.json docs/AGENT-API.md docs/llms.txt civicutility/agent_ready.py tests/test_agent_ready.py; do
  if [[ ! -f "$file" ]]; then
    echo "VERIFY-DOCS: FAILED missing $file"
    exit 1
  fi
done
for file in README.md README.txt USER-MANUAL.md USER-MANUAL.txt; do
  if ! grep -Fq "Windows 1.13.0.3 current release" "$file"; then
    echo "VERIFY-DOCS: FAILED missing current release heading in $file"
    exit 1
  fi
  if ! grep -Fq "Agent-Ready Standard v1.0" "$file"; then
    echo "VERIFY-DOCS: FAILED missing Agent-Ready Standard v1.0 section in $file"
    exit 1
  fi
done
for file in README.md USER-MANUAL.md; do
  if ! grep -Fq "Townlight Utilities implements the" "$file"; then
    echo "VERIFY-DOCS: FAILED missing Agent-Ready implementation statement in $file"
    exit 1
  fi
  if ! grep -Fq "ForkCommons Agent-Ready Standard v1.0" "$file"; then
    echo "VERIFY-DOCS: FAILED missing ForkCommons Agent-Ready Standard v1.0 link in $file"
    exit 1
  fi
  if ! grep -Fq "## Agent-Ready Standard v1.0" "$file"; then
    echo "VERIFY-DOCS: FAILED missing Agent-Ready Standard v1.0 heading in $file"
    exit 1
  fi
done
if ! awk '/Optional workpaper persistence/{p=NR} /^## Agent-Ready Standard v1\.0$/{a=NR} /^## License$/{l=NR} END{exit !(p && a && l && p < a && a < l)}' README.md; then
  echo "VERIFY-DOCS: FAILED README.md Agent-Ready section placement"
  exit 1
fi
if ! awk '/^## Architecture$/{r=NR} /^## Agent-Ready Standard v1\.0$/{a=NR} END{exit !(r && a && r < a)}' USER-MANUAL.md; then
  echo "VERIFY-DOCS: FAILED USER-MANUAL.md Agent-Ready section placement"
  exit 1
fi
if ! awk '/Optional workpaper persistence/{p=NR} /^Agent-Ready Standard v1\.0$/{a=NR} /^License$/{l=NR} END{exit !(p && a && l && p < a && a < l)}' README.txt; then
  echo "VERIFY-DOCS: FAILED README.txt Agent-Ready section placement"
  exit 1
fi
if ! awk '/^Architecture$/{r=NR} /^Agent-Ready Standard v1\.0$/{a=NR} END{exit !(r && a && r < a)}' USER-MANUAL.txt; then
  echo "VERIFY-DOCS: FAILED USER-MANUAL.txt Agent-Ready section placement"
  exit 1
fi
echo "VERIFY-DOCS: PASSED"
