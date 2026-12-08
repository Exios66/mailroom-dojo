---
title: Bugbot rules for mailroom-dojo
type: source
created: '2026-12-06'
updated: '2026-12-06'
status: draft
author: llm
generated: true
tags:
- repo-doc
- cursor
bibkey: mailroomdojo-2026-cursor-bugbot
repo_path: .cursor/BUGBOT.md
---

# Bugbot rules for mailroom-dojo

Repository path: `.cursor/BUGBOT.md` (at `47e5f17e`).

First paragraph: Cursor Bugbot reads this file on every review. Its findings are claims the author verifies, not orders (`.claude/rules/pr-flow.md`, step 5). Each finding handled on a PR is logged in `docs/review-feedback/observations.jsonl`, and this file is refined from that log on the regular review-feedback round (`.claude/rules/review-feedback.md`, ADR-0023). Change it only through such a round, or with a cited reason in the PR.

## Links (evidence in the repository)

- [[pkg-dojo]] (backticked repo path, names the package)
- [[pkg-labels]] (backticked repo path, names the package)
- [[pkg-record]] (backticked repo path, names the package)
- [[src-adr-0011-label-tiers-gold-ground-truth-silver]] (mentions ADR-0011)
- [[src-adr-0012-the-gold-gate-and-the-labeling-benchmark]] (mentions ADR-0012)
- [[src-adr-0023-review-feedback-drives-bot-rules-and-project-memory]] (mentions ADR-0023)
- [[src-claude-rules-pr-flow]] (backticked repo path)
- [[src-claude-rules-review-feedback]] (backticked repo path)
