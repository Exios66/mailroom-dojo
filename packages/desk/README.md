# mailroom-desk

The human review desk of the Mailroom (`mailroom_desk`), event-sourced on the run record
(ADR-0008, plan `docs/plans/2026-11-18-review-desk-plan.md`). Documents enter review by
configured rules; the queue is a fold over each document's `review` events, so the desk
stores nothing beside the record. It imports `mailroom_record` and `mailroom_labels` and
nothing else of the workspace, and names no document class, field or pipeline node.

Status: tasks D1 (models, review policy, reviewer registry, `enqueue`, the queue fold), D2
(assign, claim with a lease, release, escalate, defer, reopen, and resolve with a
correction blob checked against the client profile) and D3 (the case view `Desk.view` and
the label export `Desk.export_labels`, as a Python API). The `human_review` node and the
CLI (with its `export-labels` command) are task D4, the HTTP API task D5.

From the workspace root (`make install` installs every package; this installs only the
desk and what it needs, editable, because `mailroom-record` and `mailroom-labels` are not
published on PyPI):

```bash
python3 -m venv .venv && .venv/bin/pip install -e packages/record -e packages/labels -e "packages/desk[dev]"
.venv/bin/python -m pytest packages/desk/tests -q
```

## Use

```python
from mailroom_desk import (ClassDecision, Correction, Desk, FieldEntry, FieldVerdict, ReviewRequest,
                           load_policy, load_registry)
from mailroom_labels.profile import load_profile

policy = load_policy("config/review/default.yaml")
registry = load_registry("config/review/reviewers.yaml")
desk = Desk("<record root>", registry=registry)  # optional: index=Index(...), clock=..., lock_timeout=...
done = desk.enqueue(ReviewRequest(run_id="r1", doc_id="<doc sha256>",
                                  causes=["sorter_low_confidence"], requested_by="node:classify"), policy)
desk.queue("r1")                          # cases in review, in queue order (read from the log)
desk.case("r1", "<doc sha256>")           # one document's case (its last episode)
claimed = desk.claim("r1", "<doc sha256>", policy, reviewer="<reviewer id>", token="<api token>")
correction = Correction(
    doc_class=ClassDecision(verdict="accept", value="<class>"),
    fields=[FieldVerdict(field="<field>", verdict="correct", entry=FieldEntry(value="<value>"))],
)
desk.resolve("r1", "<doc sha256>", "correct", correction,
             load_profile("config/clients/<client>/profile.yaml"),
             reviewer="<reviewer id>", version=claimed.case.head_seq)  # the version decided on
desk.index_drift()                        # with an index: problem lines, [] when it agrees with the log
view = desk.view("r1", "<doc sha256>", policy, prefill={"<prefill name>": {...}})  # or a callable
view.head_seq                             # the case version to pass as version=
view.model_dump(mode="json")              # the wire shape: no file system path anywhere
export = desk.export_labels("labels/<new snapshot id>")  # a new review snapshot of every run
export.not_exported                       # what was left out and why (class decisions, rejects, ...)
```

Also `assign`, `release`, `escalate`, `defer` and `reopen` (see `desk.py`, "Case actions").

## Modules

| Module | What it holds |
|---|---|
| `models.py` | `ReviewRequest`, `ReviewerRef`, the action payloads (`enqueue`, `reopen`, `assign`, `claim`, `release`, `escalate`, `defer`) and `parse_payload`, `CaseState`; the resolution inputs (`Correction`, `FieldVerdict`, `FieldEntry`, `ClassDecision`), `ResolutionPayload` and `parse_resolution` |
| `policy.py` | `load_policy` / `parse_policy`: cause catalog, rules (first match wins, final default required), spot-check sample, claim lease, the case view's text cap, outage refusal, the policy hash |
| `reviewers.py` | `load_registry` / `parse_registry`: strict or open mode, roles, token identity, the registry hash |
| `fold.py` | `fold_case`: a document's case from its events (episode, leases, deferrals, SLA) |
| `corrections.py` | `check_correction` (a correction against its resolution and the client profile), `correction_blob` (`mailroom-desk/correction/v1`), `profile_hash` |
| `lock.py` | `desk_lock` (per run, `<root>/desk/<run_id>.lock`) and `seal_guard` (the record's seal lock; makes `seals/` durable first) |
| `view.py` | `CaseView` and its parts (`ShownBlob`, `RoleChain`, `BlobVersion`, `Prefill`, `ResolutionSummary`), `build_view`, `cap_text`, `resolve_prefill` (by name only) |
| `export.py` | `decision_rows` (which resolution counts, what is left out), `write_export` (through `build_review`), `LabelExport`, `NotExported` |
| `desk.py` | `Desk`: `enqueue`, `assign`, `claim`, `release`, `escalate`, `defer`, `reopen`, `resolve`, `case`, `view`, `queue`, `export_labels`, `index_drift`, `run`, `is_closed` |
| `errors.py` | one typed error per refusal (`AlreadyInReview`, `AlreadyResolved`, `AssignedToOther`, `StaleCase`, `InvalidCorrection`, `RunClosed`, `OutageNotReviewable`, `ExportTargetExists`, ...) |

## Rules worth knowing

- A document is in review exactly when its head event is a `review` event (the record
  index's rule). An *episode* is the review events since the document's last non-review
  event; a resolution is the next non-review event.
- Every desk append happens under the run's desk lock, with the writer id `desk`, opened,
  flushed and closed per action. For an experiment run the desk also holds the record's
  seal lock, so a seal cannot land between the "is this run closed?" check and the append.
- The record already refuses a second live writer with the id `desk` (`WriterInUse`, in
  this process or another), so two desks can never interleave in one segment. The desk
  lock's job is to turn the loser into a typed outcome: it waits its turn and then re-reads
  the case (`AlreadyInReview`, `AssignedToOther`, `StaleCase`, ...), or gives up with
  `DeskLockTimeout`, instead of meeting a raw record error in the middle of an action.
- The desk lock serializes desk actions only; it does not lock out other record writers.
  The record leaves document ownership across processes to its callers (`mailroom_record.log`,
  "One owner per document"), so the contract is: the engine flushes and closes its writer
  for a document before it hands the document to the desk, never writes to a document in
  review, and opens a fresh writer when processing resumes (an open writer caches a stale
  head) (plan follow-up 1). In one process a live writer holding the document makes
  `enqueue` raise `RecordBusy`. Across processes a broken contract forks the chain, and the
  fork is caught, not prevented: `verify_run` reports `forked_chain`, and `enqueue`, `case`
  and `queue` raise `RecordDamaged` (a process test breaks the rule on purpose).
- Never fork a process while it holds a desk lock: a `flock` belongs to the open file
  description, which `fork` shares, so a child forked without `exec` keeps the lock held
  after the parent releases it, until the child exits. Start workers with
  `multiprocessing`'s `spawn` context or `subprocess` (fork then exec): the desk's lock
  descriptors are not inheritable, so those children never hold a lock.
- A pruned run (packed, then `prune_run`) keeps its `run.json`, but its events are in its
  archive: `queue()` over every run skips it, and `queue(run_id)`, `case` and `enqueue` naming
  it raise `RunArchived`. Unpack the archive (`mailroom-record unpack`) to review it again.
- A sealed experiment run is refused (`RunClosed`); a `service_period` run is never closed.
  The closed check is repeated under the locks, so a seal that lands while an enqueue waits
  for the desk lock is still refused.
- `seal_guard` creates `runs/<run_id>/seals/` if it is missing and fsyncs it and the run
  directory on every call, because `seal_run` skips those fsyncs for a directory that
  already exists.
- The run-level chain `_run` holds run events, not a document: `enqueue` refuses it
  (`RunChainNotReviewable`), with causes or as a sample-only request.
- The log is the truth, and reading never needs the index: `queue()` folds each run from
  one ordered scan of its log (one scan per run, however many cases are in review) and
  `case()` from one scan. An index given to the desk only receives the desk's events
  (`Enqueued.index_error` says why it refused one), so a stale, locked or broken index
  changes no answer. `Desk.index_drift()` is a diagnostic that never raises: it returns
  `"<run_id>: <problem>"` lines (unknown run, index or log unreadable, document heads that
  differ), and `Index.reindex` repairs the index.
- Outage tokens (`transient_exhausted`, `provider_unavailable`) are refused in policies and
  requests: an outage makes a document wait, never park (R1).
- `enqueue` never raises after its event is durable: an `OSError` from closing the writer
  after a good flush is ignored, an index that refuses the apply is reported in
  `Enqueued.index_error`, and an SLA due time past 9999-12-31 saturates and is listed as an
  anomaly. A failed write or fsync raises `RecordWriteFailed` (the cause is the `OSError`;
  the event may be on disk, so read the case again before retrying); a read failure while
  appending is `RecordDamaged`. Times are written with a four-digit year (year 5 is `0005`).
- A forked chain (two stored events with one `seq` of a document) is `RecordDamaged` (the
  cause is the record's `ForkedChain`) for `enqueue`, `case` and `queue` alike: the record's
  `iter_events` returns both sides of a fork, and the desk never folds them into a case.
- Hostile config files are typed errors, never crashes: integers too large for a float,
  integer literals too long to read and YAML nested thousands deep are a `PolicyError` or
  `RegistryError`, and problem messages show refused values shortened.
- Leases, deferrals and SLA breach are judged when read, against the desk clock
  (injectable). A lease holds while `now < lease_expires_at`; an SLA is breached when
  `now > sla_due`.
- Free text never goes in a payload: what the reviewer is shown is a list of blob
  references (`inputs`), and those blobs must be present before the event is written.
- `requested_by`, `class_hint` and `prefill_ref` are references: ASCII letters, digits and
  `_ . : - /`, starting with a letter or digit, at most 128 characters. What that
  guarantees: no whitespace, no control, format or bidi character, nothing outside ASCII,
  and a bounded length, so no sentence, note or pasted document fits. It does not stop a
  short label (`patient-x-has-condition`) or a path-like string (`a/../../etc`): callers
  put names there, never facts about a person, and every free text goes in a blob. A
  payload can never be erased, so this matters.
- `prefill_ref` is an opaque name. D3 (and any later reader) must look it up by name and
  must never use it as a filesystem path or join it to one.

- Every case action identifies the reviewer through the registry given to the desk
  (`Desk(root, registry=...)`; without one an action raises `NoRegistry`) and records
  `{id, role, identity}` (`authenticated` with a matching token, else `asserted`) on its
  event: `actor` in a review payload, `reviewer` in a resolution payload.
- Each case action re-reads the case under the desk lock and refuses with a typed error:
  `NoCase` (never in review), `AlreadyResolved` (not in review; only `reopen` acts on it),
  `StaleCase` (the `version` given, the case's `head_seq` the caller decided on, is not the
  current one), `AssignedToOther` (another reviewer holds a live claim or the assignment;
  `assign` is refused only by a live claim of someone other than the assignee), and
  `RoleNotHeld` (`claim`, `resolve`, `escalate` and a `reopen` of a case in review act in
  the case's current `required_role`, so nobody outside it can reroute the case; the role
  an escalation sets need not be one the escalator holds; an assignee must hold the current one).
  `version` is optional for every action and required for `resolve`. In open mode roles
  are self-asserted (an unlisted reviewer may name any role), so for such a reviewer the gate
  records who claimed to act in which role; it keeps no one out. Only a strict registry
  makes it an access check.
- A claim's lease is `lease.minutes` of the policy by default (at most `lease.max_minutes`;
  30 and 480 when the policy has no `lease` section). A lapsed lease frees the case without
  an event; an assignment does not lapse, but another `assign` or the assignee's `release`
  ends it, so nothing is held for good.
- `resolve` writes the `human_correction` blob (`mailroom-desk/correction/v1`: per-field
  verdicts in the labels review shape `{field, verdict, entry: {value, evidence?, absent?},
  note?}`, the class decision, the reviewer, the client reference, the profile's client
  and hash, the case version and causes, and the blobs shown), then one event:
  `kind="output"` for `approve_as_is`, `correct` and `reclassify`, `kind="decision"` with
  `cause=<reject reason>` for `reject`; `decision={resolution, route}` (routes `archive`,
  `archive`, `reextract`, `reject`); `outputs=[the blob]`. Notes, values and evidence are
  only in the blob; the payload holds tokens, counts and hashes. Only listed fields are
  confirmed (nothing by omission).
- **Validation against the client profile** (a design choice the owner may overrule): the
  caller passes the client's `mailroom_labels.profile.ClientProfile` to `resolve`, so the
  desk names no class or field and keeps its imports to record and labels. The class
  decision must be a class of the profile; each field a field of that class, listed once;
  a list type (`entity_list`, `entity_list:<item>`) holds a list and any other type one
  value; a `label` with a vocabulary one of its values; an `absent` reason goes with the
  value `None`; every note, evidence quote, absent reason, name and string in a value is
  UTF-8 text (no lone surrogate). A correction that does not fit is `InvalidCorrection`
  before any lock or write, and its problems never echo a value or a note. The profile's hash is recorded.
- `resolve` takes an optional `client_ref` (a reference, such as `client:<name>`, for the
  client that passed the decision on). The event and blob depend only on the inputs, the
  case and the clock, so a gateway call and a direct call with the same inputs write the
  same bytes.

- **The case view** (`Desk.view`) is read from the log only and holds no file system path:
  blobs are named by hash and role, times are record timestamps, and the record root never
  appears (a test scans the serialised view for it). Each blob shown is cut to the policy's
  `view.max_text_chars` code points (20,000 by default; `truncated` and `chars` say what
  was cut); a binary blob has no text, and a tombstoned, missing or corrupt one is
  `unavailable` (with the error type, never its message). A store error while checking a
  blob's state (a permission or I/O error) marks only that blob `missing` and `unavailable`,
  with the error type, and the rest of the view renders. A `reopen` of a resolved case
  carries the shown blobs of the episode it reopens (those still present) on its event, so
  the new episode shows the same documents; a reopen of a case in review carries none.
  `versions` lists every blob of
  the document's chain by role, each hash once, where it first appeared and its state.
  Adding the `view` section changed every policy hash once (the hashed content gained a
  `view` key); spelling out the default changes nothing.
- **`prefill_ref` is resolved by name only**: `Desk.view(..., prefill=...)` hands the
  stored string to the caller's lookup (a mapping or a callable) and does nothing else
  with it: no path join, no open, no existence check. A name the lookup lacks is
  `unknown`; no lookup is `no_lookup`; a lookup that raises is `lookup_failed`; content
  that is not JSON, or nested deeper than the view's JSON depth limit (about 255), is
  `not_json`. None of these fails the view.
- **The label export** (`Desk.export_labels(out_dir, run_ids=None)`) writes one
  `decisions.jsonl` row per listed field of each counted resolution, in the labels review
  shape with `reviewer={model: "human", role: "desk:<id>"}` and `reviewed_at` the
  resolution's time, and builds the snapshot with `mailroom_labels.importers.review.build_review`,
  so the labels resolver reads the rows as silver (`near_gold`, rank `review:near_gold`) with
  the reviewer: a desk decision is a review outside a signed gold gate round (ADR-0011), and
  only a gate round makes gold. A desk row changes the resolved label only where nothing
  outranks `review:near_gold` in the client profile's `precedence` (in the mailroom-dataset
  profile `hub` does, so a correction of a populated Hub value stays a silver candidate). The
  export does not filter by split yet: a decision on a held-out document is exported like any
  other. The split filter is a desk plan D4 task that must land before the `export-labels`
  CLI ships. The
  latest resolution of a document in a run counts; earlier ones are `superseded`; a
  document back in review (`back_in_review`), a decision followed by a new review episode
  that another node's event closed (`returned_to_review`), a reject, a class decision (no
  class layer in labels yet), a tombstoned, missing or unreadable correction and a value
  the labels reader refuses are each listed in `not_exported` and counted, never fatal and
  never silent. A field's own
  note goes in its row's `note`; the case note and the reject reason never reach a row.
  `out_dir` must be missing or empty, and not a symlink (`ExportTargetExists`): every export is a new
  snapshot, never a rebuild of an existing one, and the same record with the same snapshot
  id gives byte-identical files (the id is in the manifest and defaults to `out_dir`'s name,
  so another directory name gives another manifest; pass `snapshot_id` to pin it). The snapshot is built beside `out_dir` and moved there with one rename, which
  refuses a target taken in the meantime, so of two overlapping exports to one directory
  the later one is refused and the finished snapshot stays as it is.

Test strategy: `docs/test-strategy-desk.md`.
