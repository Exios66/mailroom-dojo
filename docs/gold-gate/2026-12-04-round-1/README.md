# Gold gate round one: review packet (draft), 2026-12-04

**Status: draft, not run.** No review has happened and nothing here is gold. This folder holds
the first version of the person-review packet for the class cores that have no gold yet
(issue #25, roadmap section 2), built under ADR-0011 (label tiers) and ADR-0012 (the gold gate).
Lines marked **Guess** are choices this draft made without a written rule or an owner ruling.

## What is here

| File | What it is |
|:--|:--|
| `packet.csv` | One row per cell to review: document, field, queue (`primary` or `reserve`) and the candidate's `label_id` in the near-gold snapshot. No label values, no document text. |
| `strata.csv` | One row per class, subclass and field: documents, eligible documents, quota, what the primary list covers, and whether it meets the quota. |
| `reviewer-prompt.md` | The reviewer instructions, rendered from the field contracts of the round's five fields; `--check` reports drift when a contract changes. |
| `inputs.json` | The round id, the sampling settings and the sha256 of every input. |
| `build_packet.py` | The one-off script that wrote the four files above (see its docstring). |

All four outputs are generated. Rebuild or check them from the repository root:

```bash
python3 -I docs/gold-gate/2026-12-04-round-1/build_packet.py --out docs/gold-gate/2026-12-04-round-1 --check
```

The contracts are `config/clients/mailroom-dataset/extraction-schema/contracts.yaml` (from
#24, version `2026-12-04.7`, sha256 `e8ddc935…`, recorded in `inputs.json`).

## The round's fields, in priority order

1. correspondence `sender`, `recipient`, `communication_date`
2. corporate_record `effective_date`, `jurisdiction`

## How the packet was drawn

- **Candidates** are the near-gold labels in `labels/near-gold-2026-11-30-r4/` (silver). A
  document's subclass is the snapshot's, which carries the reviewed subclass corrections.
- **Sets:** only documents whose runbook-v2 set is `pool`, `calibration` or `dev`. `heldout` is
  never drawn.
- **Quota** per subclass and field: the subclass confirming bar of `evidence-rules.yaml`
  (`unconfirmed_by_truth`, clamp(ceil(0.1 × documents), 5, 10)), read from the file. No field
  here has gold or ground truth yet, so the quota is the whole bar.
- **Whole documents are sampled**, ranked by sha256 of `gold-r1-2026-12-04|<doc_id>`, so a
  reviewer opens each document once and checks every round field on it. The primary list grows
  until each field has its quota of populated candidates. Documented absences on those documents
  are reviewed too; they do not count toward the quota. Two primary documents (one indenture,
  one charter_amendment) have no near-gold `jurisdiction` label, so they have no jurisdiction
  cell; `strata.csv` counts them in `primary_unlabelled`.
- **Reserve:** the next 30% of the quota (at least 2 documents) per subclass, reviewed only to
  replace cells answered `unsure`.

## Size

| Class | Primary documents | Primary cells | Reserve documents | Reserve cells | Sets of the primary cells |
|:--|--:|--:|--:|--:|:--|
| correspondence | 60 | 180 | 20 | 60 | calibration 72, dev 63, pool 45 |
| corporate_record | 65 | 128 | 16 | 32 | dev 83, calibration 45 |

Every stratum meets its quota except two, which run out of eligible documents:
correspondence `attorney_demand` (3 documents, 2 outside heldout) and corporate_record
`board_resolution` (17 documents, 16 of them heldout). corporate_record `subsidiary_list` is
left out on purpose: core fields v1 excludes `jurisdiction` there, and the `effective_date`
contract says the subclass excludes it.

## How a review is recorded

The reviewer sees the document, the field and the candidate value only, never
`candidate_basis`, the queue or any earlier verdict (ADR-0012). The answer is `keep`, `correct`
(with the value and an evidence quote) or `unsure`, with the reviewer's id and initials. A cell
a person keeps or corrects is gold once the owner signs the round; an `unsure` cell stays silver
and a reserve document is reviewed in its place.

## Guesses and open points for the owner

- **Guess: near-gold r4 instead of rc.19 as the candidate source.** The gold gate design starts
  each cell from rc.19's value, but the rc.19 cut is not readable from this workspace yet (gold
  gate step G4 imports it). Near-gold r4 is committed here and covers every correspondence and
  nearly every corporate document. Its subclasses differ from rc.19's in places, so the
  correspondence quotas sum to 62 documents, not the 58 in issue #25, which came from the
  2026-12-04 silver gap catalog (in PR #27, not merged). The quotas that differ: demand 7
  against 5, letter 8 against 7, memo 9 against 7, notice 9 against 10.
- **Guess: pool and calibration as well as dev.** ADR-0012 describes a round over the dev
  split; this packet follows the round-one brief and also draws from pool and calibration
  (heldout never), which gives calibration gold for threshold fitting.
- **Guess: a direct person review of a stratified sample**, not the full round (a model review
  of every dev cell, then people on the disagreements and an audit sample). Under ADR-0012 a
  cell a person decides is gold either way, so this sample can confirm the five fields before
  the full round's tooling exists. The full round still has to run for the class's other cells.
- **Guess: one prompt for people and the model reviewer.** The design's model verdict is
  `accept`; this prompt uses the person's `keep` for both, with an optional confidence.
- **Guess: a 30% reserve.** There is no measured `unsure` rate yet.
- The field contracts are provisional until the owner approves their wording. If their wording changes, rebuild the
  prompt with the script; the packet's cells do not depend on the wording.
- The prompt is a stopgap. Gold gate step G5 part two generates the reviewer prompts under
  `config/`, and those replace this one.
