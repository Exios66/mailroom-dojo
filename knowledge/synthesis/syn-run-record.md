---
title: The run record and its guarantees
type: synthesis
created: '2026-12-03'
updated: '2026-12-04'
status: draft
author: llm
summary: The append-only, hash-chained run record (mailroom_record) and the guarantees its ADRs fix.
tags:
- record
- integrity
sources:
- "[[src-packages-record-readme]]"
- "[[src-adr-0001-event-log-is-the-only-truth]]"
- "[[src-adr-0002-per-document-hash-chains-and-chained-seals]]"
- "[[src-adr-0003-content-addressed-blobs-with-tombstones]]"
- "[[src-adr-0004-storage-formats]]"
- "[[src-adr-0005-schema-versions-and-read-time-upgrades]]"
- "[[src-adr-0006-importing-sandbox-runs]]"
- "[[src-plans-archive-2026-11-18-record-and-store-plan]]"
relations:
- target: req-r4
  type: serves
  confidence: inferred
  because: no ADR has a Serves line; the record plan the ADRs implement spells out R4 (a domain-free record) for project 1
- target: req-r7
  type: serves
  confidence: inferred
  because: no ADR has a Serves line; the record plan the ADRs implement spells out R7 (floor replay through the importer) for project 1
- target: req-r8
  type: serves
  confidence: inferred
  because: no ADR has a Serves line; the record plan the ADRs implement spells out R8 (tests per docs/test-strategy-record.md) for project 1
---

# The run record and its guarantees

Drafted by an agent from the committed docs at `bbe0d05`, with the plan's archived path
repaired at `551bcad`; not reviewed by a person.

[[pkg-record]] is one append-only, hash-chained run record with a content-addressed blob
store and a rebuildable index; it imports nothing from the other packages
([[src-packages-record-readme]]). Its plan, finished and archived since #33, is [[src-plans-archive-2026-11-18-record-and-store-plan]]
and its test matrix [[src-test-strategy-record]]. The guarantees, each from an accepted ADR:

1. **The log is the only truth** ([[src-adr-0001-event-log-is-the-only-truth]]). The SQLite
   index, the Parquet columns and the traces are derived and rebuildable. Write order is
   blob, then the event naming it, then the index; an event whose blobs are not stored is
   refused.
2. **Per-document hash chains and chained seals**
   ([[src-adr-0002-per-document-hash-chains-and-chained-seals]]). Each document has its
   own chain within a run (see [[term-hash-chain]]); a [[term-seal]] commits every chain head
   and links to the previous seal. Verify recomputes both levels and names the first broken
   entry by kind.
3. **Content-addressed blobs** ([[src-adr-0003-content-addressed-blobs-with-tombstones]]).
   Anything with content is a [[term-blob]] stored once under its SHA-256, written to a
   temporary file, fsynced and renamed, so it is whole or absent. Deleting content leaves a
   [[term-tombstone]] in its place; the hash stays in the chain, so verification still passes.
4. **Storage formats** ([[src-adr-0004-storage-formats]]). Live events are JSONL segments
   per writer; a crash leaves at most one torn last line, which readers skip and report,
   and the writer continues in a recovery segment.
5. **Stored bytes are never rewritten** ([[src-adr-0005-schema-versions-and-read-time-upgrades]]).
   Old schema versions are upgraded on read; hashes are over the stored form, so an upgrade
   never breaks a chain.
6. **Old runs are readable** ([[src-adr-0006-importing-sandbox-runs]]): the Dojo must read
   the run folders the current sandbox writes.

These guarantees are what the desk ([[syn-review-desk]]) and the Dojo ([[syn-dojo]]) build
on. No record ADR (0001 to 0006) names a requirement, and no ADR states a "Serves" line
(see [[syn-requirements-map]]). Inferred: they serve R4, R7 and R8, the three requirements the record
plan they implement spells out for project 1 ([[src-plans-archive-2026-11-18-record-and-store-plan]]:
a domain-free record, floor replay through the importer, tests that detect every failure).
The spec's requirements table also lists the record under R4, R7 and R10 (decision events).
These three links are the page's `relations`, marked `inferred`; they are named here without
wikilinks so that nothing in the text makes them look extracted.
