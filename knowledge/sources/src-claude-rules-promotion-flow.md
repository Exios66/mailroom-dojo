---
title: 'Promotion flow: develop, then staging, then main'
type: source
created: '2026-12-05'
updated: '2026-12-05'
status: draft
author: llm
generated: true
tags:
- repo-doc
- claude
bibkey: mailroomdojo-2026-claude-rules-promotion-flow
repo_path: .claude/rules/promotion-flow.md
---

# Promotion flow: develop, then staging, then main

Repository path: `.claude/rules/promotion-flow.md` (at `94be7f7b`).

First paragraph: Changes land on `develop`, are promoted to `staging` as a release candidate, and reach `main` (production) only after the merged whole has been checked and the owner agrees (ADR-0021). This rule binds every agent that opens, merges or promotes a pull request. It adds to `.claude/rules/pr-flow.md` and loosens nothing there.

## Links (evidence in the repository)

- [[src-adr-0021-development-staging-main-promotion]] (mentions ADR-0021)
- [[src-adr-0024-semantic-versioning-and-a-changelog]] (mentions ADR-0024)
- [[src-changelog]] (backticked repo path)
- [[src-claude]] (backticked repo path)
- [[src-claude-rules-parallel-work]] (backticked repo path)
- [[src-claude-rules-pr-flow]] (backticked repo path)
- [[src-claude-rules-wiki-upkeep]] (backticked repo path)
- [[src-github-pull-request-template-promotion]] (backticked repo path)
