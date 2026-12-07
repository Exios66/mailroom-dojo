---
title: .claude/agents/pre-pr-reviewer.md
type: source
created: '2026-11-18'
updated: '2026-12-06'
status: draft
author: llm
generated: true
tags:
- repo-doc
- claude
bibkey: mailroomdojo-2026-claude-agents-pre-pr-reviewer
repo_path: .claude/agents/pre-pr-reviewer.md
---

# .claude/agents/pre-pr-reviewer.md

Repository path: `.claude/agents/pre-pr-reviewer.md` (at `94be7f7b`).

First paragraph: --- name: pre-pr-reviewer description: The one fresh-context review of a PR in mailroom-dojo, before its first push. Given a summary of the request, the diff range and the draft PR description, it reviews the final diff in a single pass through a written checklist. Read-only. Always dispatch a NEW instance; never reuse one that saw the implementation. model: opus effort: high tools: Read, Grep, Glob, Bash ---

## Links (evidence in the repository)

- [[req-r8]] (requirement reference)
- [[src-adr-0021-development-staging-main-promotion]] (mentions ADR-0021)
- [[src-claude]] (backticked repo path)
- [[src-claude-rules-file-organization]] (backticked repo path)
- [[src-claude-rules-label-work]] (backticked repo path)
- [[src-claude-rules-orchestration]] (backticked repo path)
- [[src-claude-rules-pr-flow]] (backticked repo path)
- [[src-claude-rules-roadmap-trackers]] (backticked repo path)
- [[src-claude-rules-test-suite-upkeep]] (backticked repo path)
- [[src-claude-rules-wiki-upkeep]] (backticked repo path)
