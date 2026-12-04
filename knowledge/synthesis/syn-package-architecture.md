---
title: Package architecture and the one-way dependency rule
type: synthesis
created: '2026-12-03'
updated: '2026-12-04'
status: draft
author: llm
summary: Which package may import which, why the rule exists, and how it is enforced.
tags:
- architecture
- packages
sources:
- "[[src-readme]]"
- "[[src-agents]]"
- "[[src-adr-0007-shared-leaf-packages]]"
- "[[src-plans-2026-11-18-workspace-port-design]]"
---

# Package architecture and the one-way dependency rule

Drafted by an agent from the committed docs at `bbe0d05`; not reviewed by a person.

Every package lives under `packages/<name>/`, ships one module `mailroom_<name>` and is
installable alone ([[src-readme]]). Dependencies point one way, so the Dojo stays
installable on its own and the old multi-repo dependency mess (commit pins between
packages, vendored copies) cannot grow back. That is [[req-r9]].

**The table** (as stated in [[src-readme]], "Package boundaries"):

| Package | May import |
|:---|:---|
| [[pkg-common]] | nothing of ours |
| [[pkg-dictionaries]] | common |
| [[pkg-record]] | nothing of ours (adopting common is a planned follow-up) |
| [[pkg-labels]] | common, dictionaries, record |
| [[pkg-desk]] | common, dictionaries, record, labels |
| [[pkg-dojo]] | common, dictionaries, record, labels; never the engine or the desk |
| [[pkg-engine]] | common, dictionaries, record (its boundary test, on `main` since #16); reads client profiles from `config/` |
| [[planned-launcher]] | all of them |

**Shared leaves.** `common` (errors, strict YAML, hashing, JSONL IO, logging) is
domain-free, and `dictionaries` holds the versioned vocabularies and the glossary; both sit
at the bottom so any package can read them ([[src-adr-0007-shared-leaf-packages]],
[[src-packages-common-readme]], [[src-packages-dictionaries-readme]]).

**Enforcement.** `scripts/check_boundaries.py` parses (never imports) every Python file in
each package and rejects an import the table does not allow; `make boundaries` and the
workspace test run it ([[src-readme]], [[src-agents]]).

**What the graph adds.** The generator found the actual import edges in `packages/*/src`
and pyproject dependencies (the `depends-on` relations on the package pages), and reported
no package that imports another without declaring it. Checked against the table at `2b94334`:
all seven `depends-on` edges (desk to labels and record, dictionaries to common, labels to
record, engine to common, dictionaries and record) are ones it allows; the Dojo has none.

The remaining packages' port design is [[src-plans-2026-11-18-workspace-port-design]]; the
system overview is [[syn-workspace-overview]].
