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
  prompt per subclass lineage (`<set>/<class>/<subclass>.txt`), named by the schema subclass name.
- A subclass prompt asks for that subclass's effective schema: the core, minus its excludes, plus
  its family's adds, plus its own add, in that order (ADR-0010; the merger and contract design,
  section 2, adds the family step). It gives only that subclass's source line for each field (the
  contract's `by_subclass` entry, else its general source). The core prompt asks for the class
  core and lists every subclass's line, each labelled.
- **Which prompt runs.** The specialist runs the prompt built from the effective schema that
  `Lineages.effective_schema` gives the document's class and the subclass the sorter hands over
  (`specialist_prompts.select_prompt`). That lookup reads a dataset subclass name as its schema
  name first (`subclass-names.yaml`), and gives the class core, with a warning, when no subclass
  is handed over or it has no lineage. So the prompt follows the one subclass rule the schemas
  already have, and the prompt and the JSON schema sent with it are always the same schema.
- **Which subclass is scored.** The prompt follows the handed-over subclass, which is a
  prediction. Scoring follows the resolved subclass (the Hub's, with the reviewed subclass
  corrections applied): a misrouted document is scored on its true subclass's schema, and a field
  that schema does not request is "not requested", never a miss (ADR-0010). The Dojo scores
  this way already (`mailroom_dojo.field_scoring.applicability`, pull request #53).
- The prompt id (`<set>/<class>/<subclass or core>`) and sha256 are recorded with every call.
- **Families get no prompt of their own.** A family's adds reach its members through their
  effective schemas, and its members' source lines still differ (the four Medicare templates
  print the date of loss on different lines). A subclass too small to earn an add of its own still
  has a lineage, based on its family, so it gets its own prompt with its family's fields.
- **Versioned by set.** Specialist prompts are versioned by their set, like every prompt set in
  `config/prompts/` (`AGENTS.md`, "Adding a prompt set or a variant"). The labeler and reviewer
  prompts of the gold gate design (section 4b) keep their own per-file versions; both kinds come
  from the same contracts, so they cannot disagree on a convention, and only the labeler and
  reviewer prompts carry the lessons (ADR-0018).

## Consequences

- The sorter classifies the class and the subclass (glossary, "Sorter"), and the hand-off to the
  specialist must carry the subclass, in the dataset's name or the schema's. Whether the engine's
  hand-off carries it is unchecked until the engine is ported; without it every document gets the
  core prompt, which is correct but loses the subclass's source lines.
- A wrong subclass now also gives the specialist the wrong source lines. Scores stay on the
  resolved subclass's schema; the Dojo should show extraction on misrouted documents separately,
  per tier, so the cost of a wrong subclass is visible.
- 27 prompts today instead of 3, all generated and pinned in one manifest. A re-derived subclass
  lineage (a new add, an exclude, a family change) changes its prompt, and `make prompts` fails
  until the set is rebuilt.

## Alternatives considered

- **One prompt per class**: shorter to keep, longer to read, and the model picks the template.
- **One prompt per family**: fewer files, but members' source lines differ within a family.
