---
title: Code mode
type: source
created: '2026-11-18'
updated: '2026-12-04'
status: draft
author: llm
generated: true
tags:
- repo-doc
- claude
bibkey: mailroomdojo-2026-claude-rules-code-mode
repo_path: .claude/rules/code-mode.md
---

# Code mode

Repository path: `.claude/rules/code-mode.md` (at `408949e9`).

First paragraph: When a job touches many similar items, write **one script** that loops over them and prints a short digest, instead of many tool calls that each paste raw output into the conversation. Every tool result stays in context for the rest of the session, so twenty `Read`, `Grep` or `Bash` round trips cost far more than one script that returns twenty lines. This applies to the orchestrator and to every subagent; put "use code mode" in briefs for bulk work (not in the `pre-pr-reviewer`'s brief...

## Links (evidence in the repository)

- [[src-claude]] (backticked repo path)
