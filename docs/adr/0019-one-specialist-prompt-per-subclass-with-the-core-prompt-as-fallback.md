# ADR-0019: One specialist prompt per subclass, with the class core prompt as the fallback

**Status:** Proposed (waits on the owner's review)
**Date:** 2026-12-04
**Deciders:** JJB (the request of 2026-12-04 for subclass-specific schemas aligned with the specialist prompts); the build choices are the agent's, marked for review
**Design:** [`2026-12-03-gold-gate-and-subclass-schemas-design.md`](../plans/2026-12-03-gold-gate-and-subclass-schemas-design.md) (sections 1 and 4b)
**Related:** [`2026-12-03-core-extraction-schema-design.md`](../plans/2026-12-03-core-extraction-schema-design.md) (section 4), [ADR-0010](0010-core-schema-per-class-and-derived-schema-per-subclass.md) (the effective schema per subclass), [ADR-0018](0018-specialist-prompts-are-generated-from-the-core-schemas-and-field-contracts.md)

## Context

ADR-0010 makes the effective schema of a document's subclass what the engine asks for, and the
gold gate design gives each class and subclass its own labeler prompt. The specialists had one
prompt per class. The field contracts often differ by subclass: an insurance claim's date of
loss is printed on a different line by each of six templates, and a subclass may exclude a core
field (a subsidiary list states no jurisdiction or effective date). One class prompt must carry
every template's line and leave the model to work out which applies.

## Decision

- Each class whose core is selected has a **core prompt** (`<set>/<class>/core.txt`) and one
  prompt per subclass lineage (`<set>/<class>/<subclass>.txt`).
- A subclass prompt asks for that subclass's effective schema and gives only that subclass's
  source line for each field (the contract's `by_subclass` entry, else its general source). The
  core prompt asks for the class core and lists every subclass's line, each labelled.
- The specialist runs the prompt of the subclass it is handed. With no subclass, or one with no
  lineage, it runs the core prompt, the same fallback as `Lineages.effective_schema`. The JSON
  schema sent with the prompt is the same effective schema.
- The prompt id (`<set>/<class>/<subclass or core>`) and sha256 are recorded with every call.
- Families get no prompt of their own: their members' lines still differ (the four Medicare
  templates print the date of loss on different lines).

## Consequences

- The sorter-to-specialist hand-off must carry the subclass. Guess: the sandbox's sorter already
  emits one; to be checked before the first engine run.
- A wrong subclass now also gives the specialist the wrong source lines. Scores stay on the true
  subclass's schema (ADR-0010); the Dojo should show extraction on misrouted subclasses
  separately, so the cost of a wrong subclass is visible.
- 27 prompts today instead of 3, all generated and pinned in one manifest.

## Alternatives considered

- **One prompt per class**: shorter to keep, longer to read, and the model picks the template.
- **One prompt per family**: fewer files, but members' source lines differ within a family.
