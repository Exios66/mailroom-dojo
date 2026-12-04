# ADR-0018: Specialist prompts are generated from the core schemas and the field contracts

**Status:** Proposed (waits on the owner's review)
**Date:** 2026-12-04
**Deciders:** JJB (the request of 2026-12-04); the build choices below are the agent's, marked for review
**Design:** [`2026-12-03-core-extraction-schema-design.md`](../plans/2026-12-03-core-extraction-schema-design.md) (section 4)
**Related:** [the master design](../specs/2026-11-18-lean-rewrite-design.md) ("Prompt optimization": `core_v1` is a candidate set of its own), [`2026-12-03-gold-gate-and-subclass-schemas-design.md`](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) (section 4b: lessons stay in the labeler and reviewer prompts), [ADR-0019](0019-one-specialist-prompt-per-subclass-with-the-core-prompt-as-fallback.md)

## Context

The core extraction schemas cut each class to the few fields with the strongest label evidence
and a written business reason: 5 for insurance claims, 3 for correspondence and corporate
records, 1 to 5 per subclass (ADR-0010, the v1 lineages). The specialist prompts in use came from
the sandbox's prompt lineage (`deploy_v1` and the condensed prompts promoted after it). They ask
for a dozen or more fields each (11 to 17 of the profile's field names in the insurance and
correspondence prompts, by an approximate word count), including fields with weak signal in the documents, and several of
their rules contradict the field contracts (for example, the inpatient date of loss). The owner
asked on 2026-12-04 that the specialists for production deployment experiments be built from the
core schemas only, on the strongest-signal and most business-relevant fields, and not from the
sandbox's prompt artifacts. On the same day the owner had chosen that these prompts are written
in this workspace and that the sandbox pins copies of them.

The core design said a specialist prompt is "written against" its field contracts. A first,
hand-written core prompt set on an unmerged branch showed the cost: the text restated the
contracts in other words, needed its own alignment checker, and would drift from every contract
change.

## Decision

1. **Generated, never hand-written.** A specialist prompt is rendered from three inputs only:
   the effective schema lineage (which fields, in which order), the field contracts (everything
   the prompt says about a field: what it is, where the value comes from, what empty means and
   the normal form, plus the type rules and a label field's whole vocabulary), and a hand-written
   `prompt-set.yaml` that holds what those cannot: each specialist's role, a one-line description
   of each subclass, and the output rules. The hand-written file may not name a field. As every
   prompt set must (`AGENTS.md`, "Adding a prompt set or a variant"), each prompt names every
   field of its schema and every allowed value of its closed vocabularies, and keeps the
   plain-text request for JSON output.
2. **The effective schema, and nothing else.** A prompt asks for exactly the effective schema's
   fields. Candidates, proposed adds and every other profile field are never asked. Choosing the
   fields stays where it is: the evidence rules (signal), the reasons in `schema-selection.yaml`
   and the owner's sign-off (business value), and admission by a paired run. A prompt adds no
   field: a field reaches a prompt only by entering the schema, which takes the evidence rules, a
   field contract, at most one add per subclass and an entry in the admission log (ADR-0010).
3. **No sandbox prompt is a source.** The sandbox's prompt files and field lists are not read for
   the core set's text or fields. Sandbox lessons reach it only through the contracts, where each
   names its source. Nor does a prompt name the expert label sets that the contract and merger
   labels are transformed from (merger and contract design, section 1f); the builder refuses a
   rendered prompt that does.
4. **Lessons stay out of the specialist prompt.** A contract's lessons and open questions go to the
   labeler and reviewer prompts (gold gate design, section 4b). A lesson reaches a specialist only
   as a prompt variant that the Dojo has measured.
5. **A candidate set beside the default.** The set is `config/prompts/core_v1/`, status
   `candidate`. The production default does not change until a paired Dojo run on the same
   documents shows the candidate's per-field scores and confidence (master design: on at least two
   worker models from different providers). That run draws from the dev split, as admissions do;
   the held-out split is read only when the owner calls a milestone check. Its headline rests on
   gold and ground truth, with silver in rows of its own (ADR-0011). A promoted set is never
   changed in place; a change is a new set or an overlay.
6. **No selected core, no prompt.** A class whose core is a placeholder gets no prompt, as the core
   design (section 3) says for a class with no core: the sorter still classifies it, the
   specialist is not called for extraction, and the Dojo reports "no core schema", not zero.
   Contract and merger agreement prompts wait for the MAUD and CUAD build to select their cores;
   their subclass prompts then carry the family layer through the effective schema (ADR-0019).
7. **Drift fails the gate.** `make prompts` (part of `make check`) regenerates the set in memory
   and fails on any missing, changed or stray file. The manifest pins each prompt's sha256 with
   the effective schema id and hash it asks for, and the contracts version and sha256.

## Consequences

- Amends the core extraction schema design, section 4: the specialist prompt is generated from
  the contracts rather than written against them.
- Refines the master design's "Prompt optimization": `core_v1` is a new prompt set, not an overlay
  on the default, so its first comparison is set against set, class by class. Overlays apply to it
  afterwards as the design says. The master design's `deploy_v1` default, and the workspace rule
  that agents default to it, stand until the owner promotes a core set; promotion then needs that
  rule changed in `CLAUDE.md` and `AGENTS.md`.
- A contract wording change now changes the specialist's prompt. Contracts stay `provisional`
  until the owner approves them, and a prompt change refits confidence thresholds (master design).
- The sandbox pins copies of the generated files with their sha256 from the manifest (cross-repo
  follow-up, with the owner's go-ahead).
- The hand-written core prompt branch is superseded by the generated set.

## Alternatives considered

- **Hand-written prompts per class**, checked against the schema: drifts from the contracts and
  duplicates their wording.
- **Trimming the sandbox prompts to the core fields**: keeps rules that contradict the contracts and
  the framing of fields the core dropped.
- **Lessons in every specialist prompt**: longer prompts that carry labeling statistics, and nothing
  measured to show they help.
