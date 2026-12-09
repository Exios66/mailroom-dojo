---
title: "Overview: the mailroom-dojo workspace"
type: synthesis
created: '2026-12-03'
updated: '2026-12-09'
status: draft
author: llm
summary: What the workspace is, what is built, what is planned, and where to start reading.
tags:
- overview
sources:
- "[[src-readme]]"
- "[[src-agents]]"
- "[[src-claude]]"
- "[[src-specs-2026-11-18-lean-rewrite-design]]"
---

# Overview: the mailroom-dojo workspace

Drafted by an agent from the committed docs at `bbe0d05`; not reviewed by a person.

**What it is.** The workspace for the lean Mailroom rewrite: installable packages built
around one append-only, hash-chained run record ([[src-readme]]). The engine and the
launcher write records; the Dojo only reads them and is the one place a run is scored. The
master plan is the design spec ([[src-specs-2026-11-18-lean-rewrite-design]]), with ten
requirements, [[req-r1]] to [[req-r10]], and one dated build plan per project under
`docs/plans/`.

**What is built** (packages on `main`): [[pkg-common]] and [[pkg-dictionaries]] (shared
leaf libraries, [[src-adr-0007-shared-leaf-packages]]), [[pkg-record]] (the run record,
see [[syn-run-record]]), [[pkg-labels]] (label snapshots and coverage), [[pkg-desk]] (the
human review desk, see [[syn-review-desk]]) and [[pkg-dojo]] (the scoring core, see
[[syn-dojo]]). [[pkg-engine]] holds the E1 scaffold on `main` (#16, `f96635c`); step E2, the policy
compiler, is on `develop` (#122, `21c8528`), and step E3, typed handoffs and the runner, is on
`claude/engine-e3-handoffs` (#129, not merged). **Planned, not
built:** [[planned-launcher]].

**Tuning is configuration.** Classes, schemas, thresholds, policies, prompts, models and
labels live in `config/` and `labels/`, versioned and hashed into each run
([[src-claude]]). On `main` that means the client profile [[cfg-clients-mailroom-dataset]],
the review rules [[cfg-review]], the stage contracts [[cfg-contracts]], the generated
specialist prompts [[cfg-prompts]] (since #32), and six committed label snapshots
([[labels-interim-2026-11-01]], [[labels-near-gold-2026-11-17]],
[[labels-gold-review-2026-11-18-r2]], [[labels-hub-ccd040f6]],
[[labels-near-gold-2026-11-30-r4]], [[labels-subclass-corrections-df4dfd1]]).

**How work is done.** [[src-agents]] is the long-form manual; the binding rules are the
evidence contract ([[src-claude-rules-evidence-contract]]), the PR flow
([[src-claude-rules-pr-flow]]), orchestration ([[src-claude-rules-orchestration]]) and code
mode ([[src-claude-rules-code-mode]]), test-suite upkeep
([[src-claude-rules-test-suite-upkeep]]), file organization
([[src-claude-rules-file-organization]]), label work ([[src-claude-rules-label-work]]),
parallel work ([[src-claude-rules-parallel-work]]), promotion flow
([[src-claude-rules-promotion-flow]], since #63: develop, staging and main, ADR-0021), roadmap trackers
([[src-claude-rules-roadmap-trackers]], since #34: claim a step on its tracker before
starting, record shipped work with its evidence) and wiki upkeep
([[src-claude-rules-wiki-upkeep]]), which makes this wiki the first resource reference.
The owner's standing preferences and rulings are catalogued in [[src-claude-project-memory]]
(since #62). Releases carry semantic version tags and a [[src-changelog]], with `make
release-check` suggesting the next version ([[src-adr-0024-semantic-versioning-and-a-changelog]],
since #74); the launcher's one command surface is decided in
[[src-adr-0025-one-command-surface-for-the-launcher-cli-tui-and-agents]] (#77). The
package dependency rule is in
[[syn-package-architecture]]; how plans and decisions trace to requirements is in
[[syn-requirements-map]].

**Where to start.** Read [[src-readme]], then the design spec, then the plan and test
strategy of the package you work on (for example [[src-test-strategy-record]]). The
[[src-glossary]] defines the shared words ([[term-run-record]], [[term-seal]],
[[term-blob]], [[term-dojo]]). For work not on `main` yet, read [[syn-work-in-progress]];
for the extraction schemas and where each version lives, [[syn-core-extraction-schemas]].
