---
title: 'Test strategy: `mailroom_engine` (project 5)'
type: source
created: '2026-12-04'
updated: '2026-12-09'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-test-strategy-engine
repo_path: docs/test-strategy-engine.md
relations:
- target: pkg-engine
  type: documents
  confidence: extracted
  because: package named in the doc's title or first paragraph
---

# Test strategy: `mailroom_engine` (project 5)

Repository path: `docs/test-strategy-engine.md` (at `d52856f1`).

First paragraph: What the engine must prove, how each claim is tested and where the test lives. The plan is `docs/plans/2026-12-02-engine-plan.md` (build order E0 to E10, guardrails G1 to G10); the decisions are ADR-0013 (the policy file is the graph) and ADR-0014 (no patch layer). The workspace-level rules are `AGENTS.md`, section 6 (R8), and `.claude/rules/test-suite-upkeep.md`.

## Links (evidence in the repository)

- [[cfg-contracts]] (backticked repo path)
- [[cfg-policies]] (backticked repo path)
- [[cfg-prompts]] (backticked repo path)
- [[pkg-common]] (names the package)
- [[pkg-dojo]] (names the package)
- [[pkg-engine]] (backticked repo path, names the package)
- [[pkg-record]] (names the package)
- [[req-r4]] (requirement reference)
- [[req-r5]] (requirement reference)
- [[req-r8]] (requirement reference)
- [[src-adr-0013-the-policy-file-is-the-graph]] (mentions ADR-0013)
- [[src-adr-0014-no-patch-layer]] (mentions ADR-0014)
- [[src-agents]] (backticked repo path)
- [[src-claude-rules-test-suite-upkeep]] (backticked repo path)
- [[src-plans-2026-12-02-engine-plan]] (backticked repo path)
- [[src-test-strategy-desk]] (backticked repo path)
- [[src-test-strategy-record]] (backticked repo path)
