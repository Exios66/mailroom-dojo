---
title: config/policies/
type: source
created: '2026-12-09'
updated: '2026-12-09'
status: draft
author: llm
generated: true
tags:
- repo-doc
- config
bibkey: mailroomdojo-2026-config-policies-readme
repo_path: config/policies/README.md
---

# config/policies/

Repository path: `config/policies/README.md` (at `d52856f1`).

First paragraph: Routing policies for the engine: one file per policy, plus the toggle registry. A policy is the whole graph (ADR-0013): its nodes, the entry route, each node's conditional route or plain edge, the ordered rules of each route, the budgets that apply and the toggles it switches. The engine compiles it at load and will store its hash on every run (with the run header writer, a later engine step); `mailroom-engine graph --policy <name>` draws the graph from the same file.

## Links (evidence in the repository)

- [[pkg-engine]] (backticked repo path, names the package)
- [[req-r5]] (requirement reference)
- [[src-adr-0013-the-policy-file-is-the-graph]] (mentions ADR-0013)
