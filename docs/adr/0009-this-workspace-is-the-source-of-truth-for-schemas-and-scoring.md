# ADR-0009: This workspace is the source of truth for extraction schemas and scoring alignment

**Status:** Accepted
**Date:** 2026-12-03
**Deciders:** JJB (owner decisions of 2026-12-03)
**Design:** `docs/plans/2026-12-03-gold-gate-and-subclass-schemas-design.md`
**Related:** [`2026-12-03-core-extraction-schema-design.md`](../plans/2026-12-03-core-extraction-schema-design.md), [`2026-11-18-labels-plan.md`](../plans/2026-11-18-labels-plan.md), [`2026-11-18-dojo-scoring-core-plan.md`](../plans/2026-11-18-dojo-scoring-core-plan.md)

## Context

Extraction schemas, label conventions and scoring rules were defined in the sandbox
(`local-mailroom-sandbox`) and its Dojo pin, and this workspace copied them. The project plans to
move to this workspace. Two places defining the same thing drift, and agents were working from
whichever document they opened first.

The sandbox's pre-release v0.4.2 is the checkpoint of the state before this pivot: full
per-class schemas, with core-only extraction as an opt-in.

## Decision

- From 2026-12-03 this workspace defines what is extracted and how it is scored: the schema
  lineages, the field contracts, the label tiers, the gold gate and the labeling benchmark.
- The sandbox and the older Dojo follow. They carry pinned copies of these definitions, each with
  the commit and hashes it was taken from, and a check that fails on drift.
- Work that needs tooling this workspace does not have yet (model review sessions, a blind
  person-review tool) runs in the sandbox and is imported here as snapshots.
- Neither repository is patched from the other. Each change lands in its own repository.
- `docs/plans/README.md` is the index of which design is current. An agent reads it before any
  design or plan.

## Consequences

- A schema, contract or gate rule changes here first, and nowhere else.
- The sandbox's v0.4.2 pre-release is the last checkpoint built on the full schemas. Sandbox work
  after it follows these definitions.
- Until the engine and launcher exist here, some steps depend on a sandbox release.

## Alternatives considered

- Sandbox first, this workspace copies: faster for sandbox experiments, but the workspace would
  inherit definitions instead of owning them.
- Two independent definitions: rejected, they drift.
