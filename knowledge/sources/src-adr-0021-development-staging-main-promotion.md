---
title: 'ADR-0021: Changes land on develop, are promoted to staging, then to main'
type: source
created: '2026-12-05'
updated: '2026-12-07'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-adr-0021-development-staging-main-promotion
repo_path: docs/adr/0021-development-staging-main-promotion.md
---

# ADR-0021: Changes land on develop, are promoted to staging, then to main

Repository path: `docs/adr/0021-development-staging-main-promotion.md` (at `d52856f1`).

Status line: Accepted; amended by [ADR-0024](0024-semantic-versioning-and-a-changelog

First paragraph: **Status:** Accepted; amended by ADR-0024 (releases are tagged `vMAJOR.MINOR.PATCH`, not by date). The cutover began on 2026-12-07: `develop` and `staging` exist, and v0.1.0 was the first release through them (`47e5f17`). The remaining owner settings are listed at the end. **Date:** 2026-12-04 **Deciders:** JJB (owner decisions of 2026-12-04: the pipeline itself, merge commits for promotion pull requests only, and the PR-description footer...

## Links (evidence in the repository)

- [[req-r9]] (requirement reference)
- [[src-adr-0024-semantic-versioning-and-a-changelog]] (markdown link, mentions ADR-0024)
- [[src-agents]] (backticked repo path)
- [[src-claude-rules-promotion-flow]] (backticked repo path)
- [[src-github-pull-request-template-promotion]] (backticked repo path)
- [[src-specs-2026-11-18-lean-rewrite-design]] (markdown link)
