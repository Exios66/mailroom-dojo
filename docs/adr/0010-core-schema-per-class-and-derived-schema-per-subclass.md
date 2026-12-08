# ADR-0010: A core schema per class and a derived schema per subclass, each in its own lineage

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md`
**Related:** [the master design](../specs/2026-11-18-lean-rewrite-design.md) (amends "a schema per class, versioned"), [`2026-12-03-core-extraction-schema-design.md`](../plans/2026-12-03-core-extraction-schema-design.md) (its section 3 is replaced), [`2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md`](../plans/2026-12-04-merger-and-contract-schemas-from-maud-cuad-design.md) (adds a family layer between core and subclass for contract and merger; its transform layer is [ADR-0017](0017-transformed-labels-from-expert-label-sets.md))

## Context

Extracting and labelling every field at once produced fields that were nearly always empty,
truth that came from a different place than the model looked, and scores no one could attribute.
The core extraction schema design (2026-12-03) cut each class to a few fields in one versioned
file. Subclasses differ, though: an all-stock merger has no per-share cash amount, and a
subsidiary list has subsidiaries and almost never an effective date.

## Decision

- Each class has a **core** schema in its own lineage (`extraction-schema/<class>/core.v<N>.yaml`).
- Each subclass has a schema in its own lineage (`extraction-schema/<class>/<subclass>.v<N>.yaml`),
  **derived** from a named core version by an `exclude` list and an `add` list, each entry with a
  reason and its evidence.
- The effective schema (core, minus excludes, plus adds) is what the engine asks for and what the
  Dojo scores. A field outside it is "not requested", never a miss. A misclassified document is
  scored on its true subclass's schema.
- A field enters only by passing the evidence rules and having a field contract. At most one add
  per subclass, as a policy limit.
- A core change re-derives every subclass version by script. Every change is an entry in the
  hash-chained admission log.
- Each class and subclass also has a generated, standalone labeler prompt and reviewer prompt,
  built from the field contracts, versioned and hashed with what they produce.
- This replaces the single `v1.yaml` of the core extraction schema design, section 3. The rest of
  that design stands.

## Consequences

- The master design's "a schema per class, versioned" becomes "a core schema per class and a
  derived schema per subclass, each versioned in its own lineage".
- The Dojo must enforce per-subclass applicability, which its profile declared but no scorer
  read.
- Scores on the new schemas are not comparable with full-schema scores.

## Alternatives considered

- One schema per class only: loses each subclass's nuance.
- A free-standing full schema per subclass: the subclasses drift from their class, and label
  evidence per subclass is too thin to support it.
