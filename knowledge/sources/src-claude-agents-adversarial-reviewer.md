---
title: .claude/agents/adversarial-reviewer.md
type: source
created: '2026-11-18'
updated: '2026-12-05'
status: draft
author: llm
generated: true
tags:
- repo-doc
- claude
bibkey: mailroomdojo-2026-claude-agents-adversarial-reviewer
repo_path: .claude/agents/adversarial-reviewer.md
---

# .claude/agents/adversarial-reviewer.md

Repository path: `.claude/agents/adversarial-reviewer.md` (at `94be7f7b`).

First paragraph: --- name: adversarial-reviewer description: Optional adversarial review of a change in mailroom-dojo. Used only when the owner asks for it, or for a record schema, security or governance-guard change, where it replaces the pre-PR review rather than adding to it. Given a summary of the request, the diff range and the claimed evidence, it re-runs the evidence and tries to break the change in one pass. Read-only. Always dispatch a NEW instance. model: opus effort: high tools: Read, Grep, Glob...

## Links (evidence in the repository)

- [[src-adr-0021-development-staging-main-promotion]] (mentions ADR-0021)
- [[src-claude]] (backticked repo path)
- [[src-claude-agents-pre-pr-reviewer]] (backticked repo path)
- [[src-claude-rules-orchestration]] (backticked repo path)
- [[src-claude-rules-roadmap-trackers]] (backticked repo path)
