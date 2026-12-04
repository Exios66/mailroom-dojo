# Archive integration: the replicated record and the client archive hand-off

**Decision records:** none yet; ADR-0015 (replica format and anchor) and ADR-0016 (delivery on the record) are planned in step AR0.

Date: 2026-12-03. Status: **draft, for the owner's review**; Q1 and Q3 decided by the owner on 2026-12-03
(section 9). Section 9 lists every call made without the owner. It is the next design that the threshold method names
(`docs/plans/2026-12-03-threshold-method-design.md`, "Non-goals"). Asked what it should cover,
the owner chose both parts:

1. **The replicated record.** A second, verified copy of the run record (events, seals, blobs) on
   another store: what is copied, when, how a copy is checked against its seals, and how a run is
   restored from it.
2. **The client archive hand-off.** Delivering archived records to the client's own document
   archive (an insurance carrier's system), reading them back and checking them against the
   record. The record stays the source of truth.

How it was made: a panel of six read-only consultants (data and storage, SRE and operations,
security, QA and test strategy, staff engineering, CTO and product), each briefed with the same
facts and working from the code at `5a0993a`. Where they agreed, this document says so and
proceeds. Where they disagreed, section 9 gives the options and a recommendation.

## 1. Requirements

**Functional**

| # | Requirement | Source |
|:--|:--|:--|
| A1 | Every part of the record that cannot be rebuilt has a second copy: run headers, segments, column files, seals, blobs and tombstones. The derived index is never copied; `reindex` rebuilds it | master design, "The run record and store"; ADR-0004 |
| A2 | A copy is checked with the same `verify_run` that checks the store, and its seals serve as the external anchor that ADR-0002 lacks, so a rolled-back latest seal is detected | ADR-0002, "Accepted risk" |
| A3 | A run restores from the copy into an empty store, verifies, and reindexes | master design, durability row |
| A4 | Deleting content (a tombstone) reaches every copy within a stated time | ADR-0003 |
| A5 | Only production runs (`service_period`) deliver to the client archive; experiment runs never can, and a test proves it | panel, all six |
| A6 | Every delivery attempt, receipt, read-back and correction is an event in the record. What the carrier received, when, and which version can be rebuilt from the record alone | R1 auditability |
| A7 | A human correction after delivery produces a new archived version, which is delivered as superseding the earlier one | master design, version chain |
| A8 | When the replica or the carrier is down, documents wait. They are never processed again and never parked for review | master design "no document parked because of a provider outage"; engine plan E9 |

**Non-functional** (every number is provisional, to be confirmed or replaced through the threshold registry as a `policy` entry, `docs/plans/2026-12-03-design-integration.md`)

| Measure | Proposed | Why |
|:--|:--|:--|
| Recovery point, remote copy | at most one copy cycle (5 minutes) for segment tails; at most one seal period for sealed data | an hourly seal (the master design's example period) at 249 documents a minute would expose up to about 15,000 documents to one disk loss (SRE); "no accepted document is ever lost" covers a crash, not a lost disk (storage) |
| Seal period for `service_period` runs | 15 minutes | bounds the anchor's detection window; two lenses proposed 15, one 5; the master design gives hourly as an example (section 9, Q2) |
| Recovery time | one service day's run restored, verified and reindexed in 30 minutes or less, measured by a drill | SRE |
| Tombstone reaches the copy | content hidden within one copy cycle; every stored version purged within the erasure deadline (Q8: 72 hours); the daily reconcile flags any miss (4.5) | security, storage |
| Delivery backlog age | warn at 1 hour, page at 4 hours | SRE; provisional |
| Hold before delivery | 0 hours (deliver at once, correct by superseding) | CTO/PM (section 9, Q4) |
| Volume | about 200 MB of events a day (ADR-0004) and an estimated 100 KB of blobs per document; measure before sizing storage | storage (the blob figure is a guess from v1) |

## 2. What the panel found in the existing code

These shape the design. Each was confirmed by at least two lenses; the file references are at `5a0993a`.

| # | Finding | Where | Consequence |
|:--|:--|:--|:--|
| C1 | `pack_run` refuses a run whose latest seal does not cover every flushed event, and a `service_period` run keeps writing after each seal | `packages/record/src/mailroom_record/pack.py` (module doc, `pack_run`) | packs cannot replicate a live production run; the copy must be incremental |
| C2 | A pack carries blob content by default (`include_blobs=True`), and `prune_run` removes local content because "the archive keeps it"; a later `tombstone` then raises `BlobMissing` | `pack.py` (`pack_run`, `prune_run`); `packages/record/src/mailroom_record/blobs.py` (`tombstone`) | content deleted after packing survives in the pack and comes back on unpack, against ADR-0003; a pruned run's blob cannot be erased |
| C3 | `pack.json` records an absolute local archive path; `prune.json` describes one store | `pack.py` | neither is copied to the replica |
| C4 | `verify_run(log, blobs, run_id)` takes no expected seal, so it cannot use an anchor | `packages/record/src/mailroom_record/verify.py` | `verify_run` gains an optional anchor argument (record follow-up RF1) |
| C5 | One writer per document is not enforced across processes; the desk's lock orders desk actions only | `packages/record/src/mailroom_record/log.py`; `packages/desk/src/mailroom_desk/lock.py` | a delivery writer and the desk could fork a document's chain; a public run lock in the record that every writer except the engine takes is needed (RF1) |
| C6 | The desk reads the seals folder itself to tell whether a run is closed | `packages/desk/src/mailroom_desk/desk.py` | a public "is this run closed" call (RF1; also asked by the engine plan and the desk plan) |
| C7 | Event kinds and blob roles are closed sets | `packages/record/src/mailroom_record/models.py` | delivery fits the existing kinds (section 5); no record schema change |
| C8 | ADR-0002 leaves where to anchor the seal to "the deploy's decision"; the port design lists the external anchor as "open, the record work decides" | `docs/adr/0002-per-document-hash-chains-and-chained-seals.md`; `docs/plans/2026-11-18-workspace-port-design.md`, section 7 | this design settles it: the replica's write-once seals are the anchor (ADR-0015, planned) |
| C9 | "Encrypted at rest in a deploy" and "a stated retention rule" have no owner or plan | ADR-0003; master design, storage pains | owned here: section 4.4 and the retention entries in section 9 |

## 3. Architectures considered

| | A. Incremental mirror, record-sourced delivery (**recommended**) | B. Packs as the replica | C. Streaming plus a delivery database |
|:--|:--|:--|:--|
| Replica | each cycle copies only what is new, in the store's own layout, write-once keys, seal last | `pack_run` per closed run (or per period), one archive object each | a daemon tails segments to the remote store continuously |
| Delivery state | events in the document's chain, folded on read | events in the document's chain | an outbox table, then a broker to the carrier |
| Live production runs | yes | no (C1) | yes |
| Deletion | tombstones propagate; blob content stays deletable | packs keep deleted content (C2) | tombstones propagate |
| Recovery point | one copy cycle | the whole run | seconds |
| New moving parts | one record module, one launcher module | none | a daemon, a second database, a broker |
| Second source of truth | none | none | the outbox table |
| Verdict | fits every requirement with the fewest parts | fails A1 for production runs, A4 and the recovery point | fails "the record is the only truth" (ADR-0001) and costs a team of one too much to run |

The panel was unanimous on A. B is still the right tool for moving a closed experiment run
between machines, and keeps that job, with `include_blobs=False` when the target is the replica.

## 4. The replicated record

### 4.1 What is copied, in what order

The replica keeps the store's own layout for every file except segments, which it holds as
write-once parts. The store's reader lists only `<writer>[.<k>].jsonl` segment files
(`mailroom_record.log`), so a part is never read in place: restore and `verify_replica` first
reassemble the parts into those files in a staging root (4.3), and `verify_run` runs on the
staged copy unchanged. One **copy cycle** for one run first reads the number of the newest local
seal, then writes, in this order, each key once:

1. **Tombstones**, each with a delete marker on its content key (4.5), then **new blobs**
   (`blobs/<aa>/<bb>/<sha256>.zst`, written only if absent; a blob shared by many runs is copied
   once).
2. **Segment parts**: the bytes of each segment appended since the last cycle, cut at the last
   complete line, as `runs/<id>/parts/<segment>/<start>-<end>.part`, where `<segment>` is the
   segment's file name without `.jsonl` (`<writer>` or `<writer>.<k>`). Before copying, the cycle
   re-hashes the source prefix it already copied; if the prefix changed, it raises
   `SourceDiverged` and copies nothing. The replica is evidence and is never overwritten.
3. **Column files** (`runs/<id>/columns/events-<n>.parquet`) and **`run.json`**.
4. **Seals** (`runs/<id>/seals/<n>.json`) up to the number read at the start, last among the
   record's own files: a seal on the replica never names data the replica lacks. A live
   `service_period` run can write a seal after step 2 has cut the parts; that seal names events
   the parts do not hold yet, so it waits for the next cycle.
5. **A cycle manifest** (`runs/<id>/replica/<k>.json`): each segment's copied length, the
   sha256 of that prefix, and the exact list of parts that make it up (each part's start, end
   and sha256, carried over from the previous manifest plus the parts this cycle wrote); and the
   newest seal's number and hash. A cycle cuts its first new part from the previous manifest's
   copied length, so a part written by a crashed cycle (for example `0-10.part`) may overlap the
   next cycle's (`0-20.part`); only the manifest's list says which of them is committed.

A crash at any step leaves a valid prefix; the next cycle repeats it, and a key already present
with the same bytes is a no-op. A key already present with **different** bytes is
`ReplicaConflict`; for a seal, that is the rollback ADR-0002 accepted, now detected. Not copied:
`index.sqlite` (derived), `pack.json` and `prune.json` (local to one store, C3). A pruned run has
no segments left; its pack, made with `include_blobs=False`, is copied under `packs/`.

### 4.2 The anchor

The replica's seal objects are write-once, under a credential that can add but never delete or
overwrite them. That makes them the external anchor ADR-0002 asks for, without a separate
anchor service. `verify_run` gains an optional `anchor` argument (the newest replicated seal's
number and hash) and two failing kinds: `anchor_mismatch` (the local seal with that number hashes
differently) and `rolled_back` (the local seal chain is shorter than the anchor). The record
package stays offline: the caller passes the anchor in. ADR-0015 (planned) records this and
amends ADR-0002's accepted risk. On a second disk we control (Q1, its first step) no credential
stops a deletion, so the anchor then detects accidents only; it is tamper-evident once the
object-lock bucket holds it.

A cycle copies seals (step 4) before it writes its manifest (step 5), so a crash between them
leaves a seal on the replica that no manifest names. The **committed anchor** is the seal the
newest cycle manifest names. Restore (4.3) verifies against it and leaves any later seal object
alone; the restored run is the committed prefix, and the next cycle on the live store commits
the later seal (an identical key is a no-op, different bytes are `ReplicaConflict`). Rollback
detection on the live store is not weakened: its check uses the newest seal object on the
replica, committed or not, because the live store wrote that seal and must still hold it.

### 4.3 Restore

`restore_run(target, run_id, staging_root)` reads the erasure ledger (4.5) first and writes a
local tombstone for every entry, including one whose tombstone has not reached the replica yet;
it then copies the replica's tombstones, then blobs (never one that is tombstoned or has a ledger
entry), then the run's files into an empty staging root. It works only from the newest cycle
manifest: a run with no manifest has nothing committed and the restore stops with
`ReplicaUncommitted`. It rebuilds each segment file by joining, in offset order, exactly the
parts the manifest lists for that segment, each checked against its listed sha256; any other
part, such as one from a cycle that crashed before its manifest, is ignored. The first part starts at 0 and
each part starts where the one before ended, or the restore stops with `ReplicaGap`; the joined
length and prefix hash must equal the manifest's. It copies seals up to the committed anchor
(4.2) and runs `verify_run` with that anchor. Then, holding the store's erase lock (the lock
`erase` takes to write its local tombstone, 4.5), it reads the ledger again, drops from staging
and tombstones every blob with an entry newer than its first read, places the run in the store,
reindexes, and releases the lock. An `erase` committed during the restore is therefore either
seen by that second read or waits for the lock and tombstones the placed blob in its own step 2.
The ledger and tombstones first means deleted content cannot come back, even when a crash fell
between `erase` and the next copy cycle, and hidden content (4.5) is never copied. A weekly drill restores one sampled run; a monthly drill restores every
closed run and times one service day against the recovery-time target. The drill set always
holds a run with a segment in several parts and a writer with a later segment
(`<writer>.1.jsonl`).

### 4.4 Storage classes, encryption and access

| Class | Contents | On the replica |
|:--|:--|:--|
| Metadata | `run.json`, segment parts, column files, seals, tombstones, manifests | write-once (object lock or an append-only volume); holds our tokens and hashes only, no document text |
| Content | blobs | versioned but deletable, because a tombstone must remove content; encrypted by us before upload (AES-256-GCM, key from an environment variable, key id in the object metadata) |

Three credentials, each only in the process that needs it, only in environment variables:
**replica writer** (held by the copy process: adds keys, and may hide a content key behind a
delete marker, but can never remove a stored version or touch metadata), **reader** (read only;
verify and restore), **eraser** (may remove content versions; used only by the purge job, held by
the owner, never on the service host; section 9, Q10).
The engine and desk processes get none of them. The encryption key has an offline escrow held by
the owner. A hosted replica is a hosted write: off by default, and its first use needs the
owner's go-ahead.

### 4.5 Deletion and the erasure ledger

A lawful deletion goes through one command, `erase` (launcher, planned), in this order:

1. An entry in the **erasure ledger** on the write-once metadata store (content hash, reason
   token, time). If the ledger cannot be written, nothing is deleted and the command fails; it is
   retried.
2. The local tombstone, written under the store's erase lock (shared with restore, 4.3).
3. The next copy cycle copies the tombstone and hides the content key behind a delete marker
   (the replica writer can do this, but cannot remove a version). On `DirectoryTarget`, which
   keeps no versions, hiding removes the file.
4. The purge job, run with the eraser credential, removes every stored version of that content.
   It works from the ledger, is safe to repeat, and retries on each run until none is left. It
   purges only content whose newest ledger entry is an erasure: an entry with the reason token
   `held` (below) excludes that content from every purge until a later entry (`erase` by the
   owner, reason token `released`) lifts it. The ledger is write-once, so a hold is never edited
   away, only followed by a release.

A crash after step 1 leaves a ledger entry with no tombstone. The entry is the lawful intent, so
the next `erase` run or the daily reconcile completes the tombstone. The daily reconcile checks
that every ledger entry is tombstoned locally (else completes it), hidden on the replica, and
purged within the erasure deadline unless held (else the alert `ERASURE_OVERDUE`); and that every local
tombstone has a ledger entry. A tombstone without one did not come through `erase`. It is flagged
for review as possible concealment (alert `TOMBSTONE_UNRECORDED`, raised by the first reconcile
that sees it): the content stays deleted in the store and hidden on the replica (the copy cycle
hides it as for any tombstone), nothing is restored automatically, and the purge job leaves its
replica versions alone until the owner decides. The owner decides within the erasure deadline,
counted from the tombstone's time: if the deletion was lawful, the owner records it with `erase`
(a ledger entry with the reason token `recorded_late`) and the purge follows; if it was not, the
owner places a hold, written to the ledger with the reason token `held`, which keeps the versions
as evidence and stays hidden. An undecided tombstone raises `ERASURE_OVERDUE` at the deadline and
pages the owner every day until decided; content never becomes visible again by default.
Two record follow-ups make deletion whole (C2):
`tombstone` must work on a pruned run's blob, and a pack made for the replica carries no blob
content.

### 4.6 Ownership

| Piece | Home | Why |
|:--|:--|:--|
| Replica format, copy cycle, `ReplicaTarget` Protocol, `DirectoryTarget` (a second disk, also the test target), verify with anchor, restore | `mailroom_record.replica` (planned) | the record owns its file layout; the desk already shows what happens when another package reads it directly (C6) |
| Object-store target, scheduler, CLI (`replica push`, `status`, `verify`, `restore`, `erase`, `purge`), the prune guard (refuse to prune a run whose newest seal is not replicated and verified, or whose deliveries are not settled) | the launcher (planned) | backends, credentials and operator surfaces are the launcher's |

```python
# mailroom_record.replica (planned): the public surface
class ReplicaTarget(Protocol):
    def put_new(self, key: str, data: bytes | Path) -> Literal["written", "same"]: ...  # other bytes: ReplicaConflict
    def get(self, key: str, dest: Path) -> None: ...
    def keys(self, prefix: str) -> Iterator[tuple[str, int]]: ...
    def hide_content(self, key: str) -> None: ...   # copy process: a delete marker on tombstoned content
    def purge_content(self, key: str) -> None: ...  # purge job only (eraser credential): every version

def replicate_run(root: Path, run_id: str, target: ReplicaTarget) -> ReplicaCycle: ...
def replica_status(root: Path, run_id: str, target: ReplicaTarget) -> ReplicaStatus: ...  # lag in seals and bytes
def verify_replica(target: ReplicaTarget, run_id: str, scratch: Path) -> VerifyReport: ...
def restore_run(target: ReplicaTarget, run_id: str, staging_root: Path) -> VerifyReport: ...
```

## 5. The client archive hand-off

### 5.1 Shape

The record is the outbox. The engine's `archivist` writes the `archived_record` blob and an
`output` event, as the engine plan says (E6d), and does nothing remote. A **delivery worker**
(launcher, planned) folds the record to find archived documents of `service_period` runs not yet
delivered, sends each through a carrier adapter, reads it back, and writes every step as an event
in the document's own chain, with writer id `delivery`, under the record's public run lock
(RF1, C5), as the desk does (ADR-0008). Delivery never happens inside the graph, so a carrier
outage cannot park a document.

```python
class ClientArchive(Protocol):          # the adapter boundary; the carrier's real API is unknown
    def deliver(self, key: str, body: bytes, meta: Mapping[str, str]) -> Receipt: ...  # a repeated key: the first receipt
    def lookup(self, key: str) -> Receipt | None: ...   # the receipt for a key the carrier accepted
    def fetch(self, receipt: Receipt) -> bytes: ...     # read-back

def delivery_key(client: str, doc_id: str, version: int, archived_sha256: str) -> str: ...
def delivery_states(events: Iterable[Event]) -> dict[str, DeliveryState]: ...
# pending | sent | verified | mismatch | failed | dead | superseded
```

**Recovering a receipt.** The record keeps only the receipt's hash (5.2). If the worker crashes
after the carrier accepted but before the read-back, it gets the receipt back with
`lookup(key)`, or by sending again with the same key, and checks it against the recorded
`receipt_sha256`. The adapter contract kit requires at least one of the two to return the
original receipt. A carrier that offers neither (intake item 3) gets no live adapter: that is a
gate on B4, not a fallback.

Two adapters ship first: `FolderArchive` (a drop folder, the stand-in until the carrier's
interface is known, and useful for a shadow pilot) and `FakeArchive` (fault knobs, tests only).
The real carrier adapter waits for the intake checklist (section 7).

### 5.2 Events, within the closed set

| Step | Kind | Node | Payload (our tokens and hashes only) |
|:--|:--|:--|:--|
| Attempt about to reach the wire (written and flushed before the `deliver` call) | `handoff` | `client_archive` | `key`, `version`, `supersedes` (earlier archived hash or null), `attempt`, `sent_sha256` |
| Carrier accepted | `output` | `client_archive` | `receipt_sha256` (the carrier's reference, hashed: it may carry a claim number) |
| Read-back | `decision` | `client_archive` | `decision={readback: match \| mismatch \| absent}` |
| Older version not sent | `decision` | `client_archive` | `decision={skipped: superseded}`, `version` |
| Failed attempt | `error` | `client_archive` | cause token: `transient`, `rejected`, `conflict`, `in_doubt` (the outcome is unknown, 5.3) |
| In-doubt attempt resolved | `decision` | `client_archive` | `decision={resolved: accepted \| not_landed}`, `key` |

The node name and cause tokens live in `mailroom_dictionaries` (planned entries), so the engine,
the delivery worker and the Dojo share them without importing each other. The Dojo's outcome
fold ignores `client_archive` events when it counts archives, so delivery never changes a
wrong-archive number; delivery figures are their own rows (section 6).

### 5.3 Keys, versions and corrections

- **Version**: a desk correction produces a new `archived_record` blob. Its version is its
  position among the document's `archived_record` blobs in the version chain (the master design's
  ordered list of blobs per document): the first archive is version 1, each correction the next.
  It is fixed when the blob is written, needs no receipt, and is the same on every retry, restore
  and replay. Two versions never share a number, even when the first has no receipt yet.
- **Idempotency key**:
  `sha256("delivery/v1|<client>|<doc_id>|<version>|<archived_record sha256>")`. It is the same
  across retries, crashes, restores and replays, and different for every version, including a
  correction that restores earlier content (A, then B, then A again gives three keys).
- **Order**: per document, at most one delivery is in flight, in version order. Before each
  attempt the worker folds the record again. If a newer version exists, the older one is not sent
  (state `superseded`, a `decision` event), so a retry of A never lands after B. The newest
  version is delivered with `supersedes` naming the newest earlier version that may have reached
  the carrier (any version with a `handoff` event), or null. The version also goes in `meta`, so
  a carrier that keeps versions can refuse an older one (intake item 4).
- **In doubt**: an attempt whose outcome is unknown (a timeout, a dropped connection, a crash after
  the `handoff` event and before an `output` or `error` event) still counts as in flight. Before a
  newer version of that document is sent, the worker resolves it with `lookup(key)`, or by
  sending it again with the same key (5.1, "Recovering a receipt"). A timeout or dropped
  connection is recorded as an `error` event with the cause `in_doubt`, which, like `transient`,
  never counts toward the attempt limit. The resolution is its own `decision` event: a receipt
  gives `resolved: accepted` (with the `output` event), a definite "not found" after the
  carrier's stated idempotency window gives `resolved: not_landed`. The fold treats an attempt
  as in doubt until that event exists, so a restart keeps it in doubt. Until it resolves, the newer
  version waits and the backlog age alert covers the wait. Only a carrier confirmed at intake to
  refuse a version older than its newest accepted one (item 4) may skip this wait, because there
  a late older attempt cannot replace a newer one.
- **What is sent**: the `archived_record` blob as stored. If the carrier needs another format,
  the adapter applies a mapping from `config/clients/<client>/archive.yaml` (planned; versioned and
  hashed like every client file) and records the hash of what it sent.

### 5.4 Failures

| Failure | Detection | Recovery |
|:--|:--|:--|
| Carrier down | breaker opens after repeated `transient` or `in_doubt` errors (a carrier that is down mostly times out) | documents wait; backoff capped (registry `policy`); backlog age alerts and pages. A `transient` or `in_doubt` error, and any wait while the breaker is open, never counts toward the attempt limit, so an outage never sends a document to the desk (A8) |
| Receipt lost after the carrier wrote | retry with the same key; `lookup` | the carrier returns the first receipt for the key, or `lookup` finds it (5.1, "Recovering a receipt") |
| Read-back differs | `decision` with `mismatch` | one re-delivery with the same key; a second mismatch goes to the desk with cause `delivery_mismatch` (planned in `config/review/`) and pages |
| Attempts exhausted | count of `rejected` and `conflict` errors, limit from the registry | the desk, cause `delivery_dead_letter`. A document that keeps failing with `transient` errors while others deliver stays pending and shows on the backlog-age alert |
| A retry of an older version after a correction | the fold before each attempt | the older version is marked `superseded` and never sent (5.3) |
| Wrong archive found after delivery (spot check, desk, Dojo) | desk correction | supersede; a recall command lists every affected document by class, policy hash, fitted-threshold hash and time window, and sends supersede or withdraw notices (or a correction-notice report if the carrier cannot version) |
| A crash mid-delivery | the next fold | at-least-once with a fixed key, so effectively once where the carrier honours keys |
| A crash after the carrier accepted, before the `output` event | the next fold finds a `handoff` with no `output` | `lookup(key)` or a resend with the same key (5.1, "Recovering a receipt"); the `handoff` event, flushed before `deliver`, already counts the version as possibly at the carrier, so a later correction names it in `supersedes` |

## 6. Operations and measures

**Alerts** (new watchdog rules on the launcher's services snapshot,
`docs/plans/2026-12-02-launcher-operator-tools-plan.md`; thresholds in the registry):
`REPLICA_LAG` (more than two cycles behind), `SEAL_STALE` (newest flushed event newer than the
newest seal by two periods), `ANCHOR_MISMATCH` and `REPLICA_CONFLICT` (page; stop sealing and
pruning; investigate), `REPLICA_VERIFY_FAIL`, `BREAKER_OPEN`, `DELIVERY_BACKLOG_AGE`,
`DELIVERY_MISMATCH`, `ERASURE_OVERDUE`, `TOMBSTONE_UNRECORDED`.

**Deployment shapes**: on a laptop, the replica is a second directory and `replica push --once`
runs after a run; under Compose, `replicate` and `deliver` are two restarting services on the
store volume with the replica on a separate mount; in a production deploy, the same two services
with the object-store target.

**Dojo measures** (planned `design` rows in the metric table, per the D2 rules): delivery
latency (p95, archive `output` to verified read-back), backlog at seal, failure rate,
read-back mismatch count (a gate: must be 0) and duplicate deliveries. All are read from record
events. Replica lag is not in the record, so it belongs to the operator floor, not the Dojo.

## 7. What the carrier must tell us (intake checklist)

The real adapter is not built until these are answered. Send them to the carrier:

1. Interface (API, file drop or batch), authentication and test environment.
2. Record format they expect, and whether they store it as sent or transformed (this decides
   whether read-back compares hashes or fields).
3. Whether they acknowledge with a receipt, and whether they deduplicate by a key we supply, or
   let us look a record up by it.
4. Whether they support new versions, supersede and withdraw, or only a manual correction notice.
5. Whether a record can be read back for verification.
6. Size and rate limits, maintenance windows and their delivery service level.
7. Whether they keep the source document and for how long; their retention and deletion rules
   and how a deletion request reaches us.
8. Data residency and encryption requirements; the audit evidence they expect.
9. Who receives correction notices.
10. How documents reach them today, and whether cutover needs parity with that.

## 8. Build order

| Chunk | What | Waits for | Proof gate |
|:--|:--|:--|:--|
| AR0 | ADR-0015 (replica format and anchor; amends ADR-0002 and ADR-0004) and ADR-0016 (delivery on the record) | this design's approval | docs checks |
| RF1 | Record follow-ups, tier 3 review: public run lock for every writer except the engine (the desk adopts it); public `is_closed`; `verify_run` anchor argument with `anchor_mismatch` and `rolled_back`; `tombstone` on a pruned run's blob; replica packs without blob content | AR0 | fault and property tests; one mutation per behaviour red |
| AR1 | `mailroom_record.replica` with `DirectoryTarget` and an in-memory target | RF1 | the claim-to-test table below; works now over imported and synthetic runs. On a second disk the anchor detects accidental rollback only, until AR2's bucket (Q1) |
| AR2 | Launcher: object-store target (stubbed client in tests), scheduler, replica CLI, prune guard | AR1, the launcher scaffold | contract kit shared with AR1; no network; a real bucket only after the owner's go-ahead |
| B1 | Delivery fold, `FolderArchive`, `FakeArchive`, the adapter contract kit, dictionary tokens | RF1 | `DeliveryMachine` (below) over synthetic archivist events |
| B2 | Desk causes `delivery_mismatch` and `delivery_dead_letter` in `config/review/` | B1 | desk policy tests |
| B3 | Replica and delivery in the service loop | engine E6d (archivist contract), E9 (seal timer, breaker); launcher L2, L7 | `kill -9` of each process; backlog drains after an outage |
| B4 | The real carrier adapter; shadow delivery first, then live | the checklist answered; the owner's go-ahead for the first live write | the adapter passes the contract kit against the carrier's test environment |
| B5 | Delivery and replica views on the TUI and floor | launcher operator tools | ported render tests |

AR1 and B1 can start as soon as RF1 lands; nothing in AR0 to B2 waits for the engine.

**Tests** (R8; QA lens). Two stateful machines in the style of `packages/record/tests/test_record_machine.py`:

- `ReplicaMachine` (append, seal, tombstone, replicate with a crash at step k, write a seal
  mid-cycle, damage the replica, roll back, restore). Invariants: the audit reports exactly the
  injected problems; no seal appears on the replica before what it names, including a seal
  written mid-cycle; a repeat cycle with nothing new writes nothing; a tombstoned blob's content
  is hidden on the replica after the next cycle and gone after the purge; a restored run
  verifies and matches the anchor.
- `DeliveryMachine` (archive, correct, fault the adapter, tick a fake clock, deliver, create
  experiment runs). Invariants: every archived document is in exactly one delivery state; the
  carrier holds the latest version; at most one live copy per key; experiment runs make no
  adapter call; the state rebuilds from the record alone.

| Claim | Fault | Mutation that must turn a test red |
|:--|:--|:--|
| A crash mid-cycle leaves a consistent replica | crash at every step | write the seal before its blobs |
| A seal written mid-cycle waits for the next cycle | write a seal, and events after the cut, between steps 2 and 4 | copy every seal present at step 4 instead of those up to the number read at the start |
| A dropped or altered object is caught | `ack_but_drop`, `alter` | trust the listing instead of fetching and hashing |
| A seal rollback is detected | delete the latest seal and its tail locally | ignore the anchor |
| Tombstones propagate | sentinel scan of the replica | skip tombstones in the cycle |
| A restore rebuilds segments from their parts | a segment in three parts; drop the middle part | join the parts in listing order without the gap check |
| A crash mid-erase never brings content back | crash after the ledger entry; a tombstone with no ledger entry | restore content when the ledger entry is missing |
| A restore never brings back content erased before the next cycle | `erase`, then restore before the copy cycle runs | skip the ledger read in `restore_run` |
| A restore uses only committed data | crash after a part or a seal is copied, before the manifest, then a cycle that cuts an overlapping part | join every part present on the replica, or verify against the newest seal object instead of the manifest's |
| An erase during a restore never places erased content | `erase` between restore's first ledger read and placement | skip the second ledger read under the erase lock |
| A hold is never purged | a `held` entry, then a purge run | purge every ledger entry regardless of its reason token |
| A repeat cycle is a no-op | count writes | drop the "already present" check |
| The carrier being down never marks a delivery done | `down` | swallow the error |
| A carrier outage never dead-letters | `down` past the attempt limit | count `transient` errors toward the limit |
| A timeout storm opens the breaker | the carrier times out every call | open the breaker on `transient` errors only |
| A lost receipt does not duplicate | `ack_lost_after_commit` | drop the idempotency key |
| A receipt is recovered after a crash | crash between acceptance and read-back | skip `lookup` and the resend |
| An accepted version is never missing from the record | crash after the carrier accepted, before the `output` event | write the `handoff` event after the `deliver` call |
| A read-back mismatch is caught | `readback_alter` | skip the read-back |
| A correction is re-delivered | correct after delivery | deliver only the first version |
| Pending versions get distinct numbers and keys | correct before the first receipt; correct A, B, then A again | number versions by receipts; drop the version from the key |
| A stale retry never overtakes a correction | fail A, deliver B, retry A | drop the superseded check |
| A timed-out attempt never lands after a correction | time out A at a carrier that applies it late, correct to B, restart the worker | send B while A is in doubt, or fold an `in_doubt` error as resolved |
| Experiment runs never deliver | count adapter calls | remove the run-kind check |

The record's `Faults` helper patches local file calls only, so the object store and the carrier
get their own fakes with fault knobs, each with a positive control.

## 9. Calls for the owner

| Q | Question | Options | Recommended | Why |
|:--|:--|:--|:--|:--|
| Q1 | **Decided 2026-12-03: (c).** Where do the replica and its write-once seals live? | (a) a second disk or host we control; (b) an object store with object lock in an account the owner holds; (c) both, (a) first | (c) | (a) needs no hosted write and can start now; (b) is the durable, tamper-evident answer and is a hosted write that needs the go-ahead. The location is a one-way door for privacy and retention. Until the bucket exists, the anchor (4.2) sits on a disk we control and can be deleted, so it detects an accidental rollback but not a deliberate one |
| Q2 | Seal period and copy cycle for production runs | seal hourly (the master design's example), every 15 minutes, or every 5; copy cycle 5 minutes including unsealed tails, or at each seal only | seal every 15 minutes; copy every 5 minutes, tails included | bounds both the loss on a lost disk and the anchor's detection window; the master design names the period only as an example, so no amendment is needed |
| Q3 | **Decided 2026-12-03: (a).** Where the delivery worker lives | (a) a launcher module; (b) a new package `packages/delivery` (proposed, not created) that can be built before the launcher scaffold | (a) | one fewer package for a small team; the carrier interface is unknown, so there is no rush to build delivery before the launcher exists. (b) only if the owner wants B1 now |
| Q4 | Deliver at once, or hold for a spot check | hold N hours for the sampled share; deliver at once and correct by superseding | deliver at once (`hold_hours: 0` in the registry) | the desk already spot-checks archived documents and the correction path is needed anyway; a hold adds a second state machine |
| Q5 | Pilot delivery mode | live from the start; shadow (drop folder or the carrier's staging) first | shadow first, live only on the owner's go-ahead | the first live write to the carrier is a one-way door |
| Q6 | Retention | per class, from the carrier's legal period | registry `policy` entries: replica keeps metadata for the carrier's legal period (ask them); local store prunes 30 days after a run closes and its replica verifies; an expired blob is removed only when no retained run names it | the master design promises a stated retention rule (C9) |
| Q7 | Lock mode on the write-once store | governance (an admin can lift it) or compliance (no one can) | governance until the carrier's contract states its audit retention, then compliance | compliance is irreversible |
| Q8 | Erasure scope | our copies only, or also a notice to the carrier | erase every copy we control within 72 hours; send the carrier a signed erasure notice and record its outcome | the carrier's copy is its system of record |
| Q9 | Length of a production run (`service_period`) | one UTC day, or decided separately | one UTC day | bounds verify, pack and prune to about one day's data; reviews that outlive the day write into the still-open run, so replication never waits for a run to close |
| Q10 | Where the purge job (the eraser credential) runs | (a) the owner runs `purge` by hand; (b) a scheduled job on a host the owner controls, apart from the service host; (c) on the service host | (b), and (a) daily until that host exists | a compromised service host then cannot destroy replica content; the copy process's delete marker already hides content within one cycle, so only the final purge waits, inside the 72-hour deadline (Q8) |

**Calls made without the owner (correct if wrong):** the three credentials and their split; the
encryption scheme; the erasure ledger, written before the tombstone; hiding content by a delete
marker in the copy cycle and purging it in a separate job; segments stored as parts and joined on
restore; the delivery event mapping in 5.2; version numbers from the version chain; the
idempotency key formula; one delivery in flight per document, in version order; hashing carrier
receipts rather than storing them, which requires the carrier to return a receipt by key; sending
mismatches and dead letters to the desk; `transient` errors never counting toward dead-lettering;
the alert names; the proposed Dojo rows; delivery only from `service_period` runs.

## 10. Not now

Hot standby or failover, multiple regions, copies of copies, a broker or streaming copy faster
than once a minute, a generic exporter framework, an outbox table, a plug-in group for one
carrier, Merkle proofs, sync from the carrier back to us, deleting anything on the carrier's side
ourselves, and copying the index.
