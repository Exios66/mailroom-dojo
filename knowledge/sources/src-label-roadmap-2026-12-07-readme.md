---
title: Phrase grounding cut-off for the Dojo audit, 2026-12-07
type: source
created: '2026-12-11'
updated: '2026-12-11'
status: draft
author: llm
generated: true
tags:
- repo-doc
- docs
bibkey: mailroomdojo-2026-label-roadmap-2026-12-07-readme
repo_path: docs/label-roadmap/2026-12-07/README.md
---

# Phrase grounding cut-off for the Dojo audit, 2026-12-07

Repository path: `docs/label-roadmap/2026-12-07/README.md` (at `d52856f1`).

First paragraph: The one-off fit behind `audit.phrase_cutoff` in `config/clients/mailroom-dataset/scoring.yaml` (owner ruling 2026-12-07: an entity name is grounded only when the document holds it as a phrase, not when 70% of its words appear anywhere). The scripts here build grounding pairs from the labels this repository already pins, score them with the Dojo's own `phrase_support` and with the old token rule, and fit the cut-off. **No file here holds a label value or document text**: the pairs the scripts...

## Links (evidence in the repository)

- [[cfg-clients-mailroom-dataset]] (backticked repo path)
- [[labels-hub-ccd040f6]] (backticked repo path)
- [[labels-near-gold-2026-11-30-r4]] (backticked repo path)
- [[pkg-dojo]] (backticked repo path, names the package)
- [[src-claude-rules-label-work]] (backticked repo path)
