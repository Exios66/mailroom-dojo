# labels

Committed label snapshots for the `mailroom-dataset` client. Each subdirectory is one
snapshot: `.jsonl` data files plus `manifest.json` (sha256, row count and size of every
file, the source, the builder, accepted warnings and `manifest_hash`). Loading verifies
the manifest before reading a row, so an edited file is refused. Never edit a snapshot by
hand; rebuild it with its importer (`packages/labels/README.md`, "Rebuild the committed
snapshots") and check it with `--check`.

| Snapshot | Kind | Source | Files | Rows | Size | Status words it gives |
| --- | --- | --- | --- | --- | --- | --- |
| `hub-ccd040f6/` | `hub` | Hugging Face `Lucius-Morningstar/mailroom-dataset`, `ground_truth` config at revision `ccd040f6a1b6b414bdefd161cdc622b68f6dacf8`, every shard checked against the dataset's `manifest.txt` and every document's text against `content_sha256` | 1 | 3,302 | 8.6 MB | `hub` |
| `interim-2026-11-01/` | `interim` | sandbox `Exios66/local-mailroom-sandbox` `data/labels/interim` at `93f298c2c03c58d36c5ef15874736c6ea211d9ab`, checked against its `MANIFEST.json` | 5 | 1,111 | 0.8 MB | `interim` (`disputed` never truth) |
| `near-gold-2026-11-17/` | `near_gold` | same sandbox commit, `data/labels/gold-overlay` | 3 | 953 | 2.7 MB | `near_gold` |
| `near-gold-2026-11-30-r4/` | `near_gold` | sandbox `data/labels/gold-overlay` at `df4dfd1abdf40df875454a04371a83ac3d35a831` (overlay built 2026-11-30), checked against its `MANIFEST.json`; evidence excerpts over 240 characters (`config/clients/mailroom-dataset/overlay-import.yaml`) replaced by a concise excerpt centred on the label value, with a `full_span` pointer (646 of 13,570; 1,162,667 characters before and 947,538 after, recorded in the manifest), label values unchanged. It replaces three unmerged imports of the same overlay: `near-gold-2026-11-30` (wrong known-warning reasons, uncapped excerpts), `near-gold-2026-11-30-r2` (head-cut excerpts, no pointer) and `near-gold-2026-11-30-r3` (the same rows, with a manifest pointer to a branch commit that a squash merge drops) | 4 | 1,922 | 7.8 MB | `near_gold` |
| `subclass-corrections-df4dfd1/` | `subclass_correction` | sandbox `data/labels/review/subclass_corrections.jsonl` at the same commit: the reviewed subclass decisions only (66 `correct`, 1 `rejected`), never their evidence quotes, notes or run text | 1 | 67 | 0.02 MB | none (no labels: a fitting `correct` decision is the document's subclass, and a label made for it is not stale) |
| `gold-review-2026-11-18-r2/` | `review` | review decisions (Claude Opus audit of the correspondence catalog, owner decisions, missing-field entries; project files) and the sandbox review desk log at the same commit, derived from snapshot `gold-review-2026-11-18` (manifest `cf19afd1b077056bc64d2d666bafb23f2bfe301d1c3f19b64121f7e50895c6bf`) with the reviewer's initials in notes replaced by `review desk` (`packages/labels/scripts/derive_review_snapshot.py`) | 1 | 1,050 | 0.4 MB | `gold` (the 8 human desk decisions, read through the review v1 to v2 upgrade as gate basis `legacy_human`; gold only because the profile pins this snapshot's manifest hash under `legacy_gold_reviews`), `near_gold` (Claude audit) |

Which snapshots are read together is named in `config/clients/mailroom-dataset/label-sets.yaml`:
`current` (`hub-ccd040f6`, `interim-2026-11-01`, `near-gold-2026-11-30-r4`,
`gold-review-2026-11-18-r2`, `subclass-corrections-df4dfd1`; what field evidence reads, its pooled counts
leaving out the documents of the sets the evidence rules name under `pooled_exclude_sets`, today `heldout`
and `heldout-retired`, which count only in their own per-set columns) and `2026-11-18` (the same with
`near-gold-2026-11-17`; the set behind the committed 2026-11-18 reports). A set holds one
near-gold snapshot: the 2026-11-30 import replaces the 2026-11-17 one in `current`, and the older
snapshot stays committed, unchanged. The rest of this section describes the `2026-11-18` set.

Use them together: `load_label_set` over the four directories of a set with
`config/clients/mailroom-dataset/profile.yaml` resolves one label per document field by
the profile's precedence (`review:gold`, `interim:correction`, `transformed:exact`, `staged`,
`hub`, `review:near_gold`, `interim:gap_fill`, `interim:derived`, `hub:absent`, `near_gold`,
`transformed:heuristic`; no `staged` or `transformed` snapshot is committed yet). A run records the set as `label_snapshot_ids()`
(`<snapshot_id>@<manifest_hash>` per snapshot).

Every resolved label carries a tier (ADR-0011), from the profile's `tiers`: `gold` (status
`gold`: a decision of a signed gold gate round, or one of the 8 earlier human desk decisions
in the review snapshot the profile pins under `legacy_gold_reviews`),
`ground_truth` (statuses `hub` and `transformed_exact`) and `silver` (statuses `interim`,
`near_gold`, `staged` and `transformed_heuristic`; ADR-0017).
Until gold gate step G6 adds signed round files, a review row's `gate` block (round id, basis,
signer initials) is taken as written: nothing yet checks it against a signed round.
Silver is a tier, not a status word, and stays scorable; the coverage report counts each
field by tier. On this set: 8 gold, 26,178 ground truth and 7,530 silver labels (25,449 and
7,526 of the last two scorable).

```bash
mailroom-labels verify --strict --profile config/clients/mailroom-dataset/profile.yaml \
    labels/hub-ccd040f6 labels/interim-2026-11-01 labels/near-gold-2026-11-17 labels/gold-review-2026-11-18-r2
```

The `2026-11-18` set verifies strictly with 0 errors and 13 warnings, each accepted with a reason in
the manifest of the snapshot that raises it (`config/clients/mailroom-dataset/known-warnings.yaml`): 7 decisions aimed at a
label no layer holds and 6 interim labels for documents the Hub re-filed under another
subclass. Counts, coverage and the sandbox cross-check are in
`docs/reports/labels/data-quality-2026-11-18.md` and `coverage-2026-11-18.md`;
`packages/labels/tests/test_real_snapshots.py` pins them.

The `current` set verifies strictly with 0 errors and 38 warnings, all known: the 31 rows of
`near-gold-2026-11-30-r4` whose subclass differs from the Hub index (each carries the subclass
a reviewed correction gives, so the documents take it and verify; the Hub index keeps its own
until the staged import, gold gate step G4), the 6 interim warnings above (those 6 documents are
unverified and not scored) and 1 decision aimed at a label no layer holds (the other 6 such
decisions now meet a near-gold label). On it: 8 gold, 26,178 ground truth and 14,765 silver
labels (25,449 and 14,726 of the last two scorable); the same test file pins it.

```bash
mailroom-labels verify --strict --profile config/clients/mailroom-dataset/profile.yaml \
    labels/hub-ccd040f6 labels/interim-2026-11-01 labels/near-gold-2026-11-30-r4 labels/gold-review-2026-11-18-r2 \
    labels/subclass-corrections-df4dfd1
```

The snapshots hold label values and evidence excerpts quoted from the documents; full document
text only by hash. Label values are field values as the sources state them, and some are long
verbatim excerpts (CUAD clause labels in the Hub snapshot, for example). Near-gold evidence
excerpts are at most 240 characters in `near-gold-2026-11-30-r4` (the cap in
`config/clients/mailroom-dataset/overlay-import.yaml`); the earlier `near-gold-2026-11-17`,
imported without a cap, has excerpts of up to 1,038 characters.

In `near-gold-2026-11-30-r4` the **concise excerpt is the evidence of record**. A shortened
excerpt is a window of the full one centred on the label value, and its `full_span` pointer
(source file at `df4dfd1`, document and line, field, evidence index, the full excerpt's sha256
and length, the window's offsets in it, the value status) is a reference only: it never
overrides the concise excerpt, and nothing in resolution, the quality gate or the reports reads
it. The full excerpts live in the sandbox at `df4dfd1`, where each pointer names them.
`mailroom-labels check-full-spans --snapshot <dir>
--source-root <sandbox at df4dfd1>` re-derives every concise excerpt from its pointer.

To add a snapshot: run the importer into a new directory named `<kind>-<date or revision>`,
verify the set, regenerate the reports, update the golden counts for the intended change,
and commit the snapshot on its own.
