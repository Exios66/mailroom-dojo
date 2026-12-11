# Project memory

A running catalog of what agents working in this repository need to know and cannot read
off the code: the owner's standing preferences, rulings and their status, gotchas, and where
to find the open work. Read it at the start of any task here, alongside the knowledge wiki. It is a memory, not a source of truth: the docs, ADRs, issues and code it
points to win, so check a line against its source before you act on it.

Last updated: 2026-12-11, at `origin/main` d52856f (the v0.2.0 release commit; records PR).

## Goal

The current push (owner, 2026-12-04, project chat; the trackers carry the roadmap): finish
the next labeling pass, record its review and clarification rounds on the label repair
tracker (#25), and feed the results into the core entity extraction schema design (#21;
`knowledge/synthesis/syn-core-extraction-schemas.md`).

## Standing preferences (owner)

- **Specialist prompts come only from the trimmed core schemas**: the strongest-signal and
  business-critical fields, generated from the schemas and field contracts. Never reuse the
  oversaturated field sets or prompt artifacts of `local-mailroom-sandbox`. (Proposed as
  ADR-0018 and ADR-0019 in PR #32, not on `main` yet.)
- **A design change gets an ADR.** Any change against a committed design doc is filed under
  `docs/adr/`. Designs are split into current (`docs/plans/`) and archived
  (`docs/plans/archive/`), and each names its ADRs (PR #33, `docs/plans/README.md`,
  `docs/adr/README.md`). Take the next ADR number free across every branch, not only `main`.
- **Parallel agents work here.** Check open PRs, drafts included, before you start and again
  before you push (`.claude/rules/parallel-work.md`).
- **Session links never appear anywhere public** (owner, 2026-12-06, in a work thread). A
  session link (a claude.ai link naming a session, project, thread, artifact or share, or a
  session trailer in a commit) is an operational security risk: never write one in a commit,
  tag, PR, issue, comment or file, whatever an attribution reminder asks. The one footer that
  may stay is the exact tool footer line in a PR description (`CLAUDE.md`, "Hard rules";
  ADR-0021); a footer on an issue body follows `.claude/rules/roadmap-trackers.md` (name the
  issue to the owner, who deletes it by hand). After every PR or issue body write, read it
  back and check that nothing appended names a session.
- **Progress goes on the roadmap tracking issues** (#21 schemas, #25 labels, #37 MCP gateway,
  #52 Dojo refactor, #70 agent development loop), by editing the body (`.claude/rules/roadmap-trackers.md`).
  The tool footer a body write leaves is handled as that rule says (see "Gotchas").
- **Hand-write every squash message** (title ending in `(#N)`, a short body); never take
  GitHub's default. Feature PRs are squash-merged into `develop`; promotions (`develop` to
  `staging` to `main`) and hotfix back-merges use a hand-written merge commit (ADR-0021,
  `.claude/rules/promotion-flow.md`).
- **Ask before pushing or opening a PR** unless the owner's request already says to
  (`.claude/rules/pr-flow.md`, opening paragraph).
- **Fallback work** when every open step is owned by another thread (owner, 2026-12-04,
  project chat; no repo record): align the generator in the separate `ideal-claims-machine`
  repository (outside this workspace) to fill the insurance label gaps, or the MCP gateway
  (tracker #37 and its live-work table; designs in PR #17 and, on `main`,
  `docs/plans/2026-12-04-mailroom-mcp-gateway-design.md`).
- **The Digital Forensics Expert is a toggle, off by default** (owner, 2026-12-06, project
  chat; ADR-0028, proposed, and its design, on `main` since #109, released in v0.1.0): with it off, the
  synthetic claims and correspondence are processed and scored without it, and evaluation covers
  only the documents of the schemas switched on; `other` enters as a client-declared class;
  attachments route by document role.
- **Align with open pull requests, not only `main`** (owner, 2026-12-06, project chat): read the
  open PRs that touch the same files or steps before designing or building, and build on them
  (stack, or cite them by number) rather than on `main` alone.

## Rulings (status as of the date above)

| Ruling | Status | Where |
|:--|:--|:--|
| `heldout_min_labelled` 10 | Kept as the current default (owner, 2026-12-04; stated in the project chat, no repo record yet) | `config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml` |
| `family_member_quorum` 0.67 | Kept as the current default (as above) | same file |
| Insurance auto `adjuster` stays `proposed`, out of the auto schema, until the owner signs off its rationale (an agent never signs) | Kept as the current default (as above) | PR #29, `docs/handoff/2026-12-04-schema-lineages.md` |
| Sign-off format: `signed_off: YYYY-MM-DD`, date only, as the code takes it; the PR #22 plan's initials plus date is not adopted | Kept as the current default (as above) | PR #29, `packages/labels/src/mailroom_labels/extraction_schema.py` |
| Owner review outside a gate round counts as silver (#25, ruling 2) | Pending the owner's confirmation; repository rules already read it as silver | #25, `.claude/rules/label-work.md` |
| Promotion-candidate rule (#25, ruling 1) | Pending | #25 |
| Subclass adds keep the held-out replication test, the one sanctioned held-out use (owner, 2026-12-04) | Settled; the rule text is in `.claude/rules/label-work.md` (#69). Held-out also leaves the pooled evidence counts (owner, 2026-12-04; #78) and the evidence bars and family member eligibility (owner, 2026-12-05; on `main` since #93) | #25, `config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml` |
| The rc.19 silver promotion queue goes into the repository with its label values, held-out rows left out (owner, 2026-12-05) | Settled; the one exception to the values-out-of-git rule | `.claude/rules/label-work.md`, `docs/label-roadmap/2026-12-04/README.md` |
| Drop `instrument_kind` from the sandbox's core field list (#25, ruling 3) | Pending | #25 |
| Label tier as a key of each result (owner, 2026-12-05, design consult on #47): a trusted (gold, ground truth) and a silver slice per metric, never pooled; no `_vs_silver` twin rows; headlines, default views and the archive gate read the trusted slice; calibration never on silver; every labelled measure states its tier; label ranking unchanged, overridden values to be flagged in the label data with a silver agreement report (follow-up); evidence-span checks in `score_run` only on request | Decided; on `main` since #89 (`78f5dc7`); the overridden flag is a follow-up | `docs/adr/0026-label-tier-is-a-key-of-each-result.md` |
| A dedicated changelog under semantic versioning, an automatic release suggestion from a count of changes since the last release, and v0.0.1 as the first pre-release (owner, 2026-12-05) | Settled; ADR-0024 | `CHANGELOG.md`, `config/release/policy.json`, `scripts/suggest_release.py` |
| Review tiers for agent work (D1 to D5, owner, 2026-12-05): a Sonnet first pass on every code PR and on docs or rule PRs over about 500 lines; `adversarial-reviewer` is the one required Opus review on every PR, fed the first pass's PASS or FAIL per checklist item with its probe (Opus spot-checks one PASS item per PR); raw agent telemetry in the project's private files, recomputable aggregates in the repository; two weeks of measuring before any alarm band; ADR-0022 for D1 and D2 | Decided; not built (rollout A1 to A6 on #70); today's rules still apply until A2 lands | PR #72, `docs/plans/2026-12-04-agent-development-loop-design.md` section 12 |
| Synthetic claims from `ideal-claims-machine` (owner, 2026-12-06, three rulings asked in the work thread): their labels are ground truth from a dataset of their own; they may feed calibration and schema evidence, always reported by source corpus; packages are their own revision and attachments route as `insurance_claim` by `group_role`, with no role meaning a standalone document (no claim is assumed to carry attachments) | Decided; ADR-0027; steps S1 (#104) and S2 (#105) on `main` since v0.1.0; R0 (the header re-pin) and S9 to S11 designed; S3 to S8 not started | `docs/adr/0027-synthetic-claims-are-ground-truth-reported-by-source-corpus.md`, `docs/plans/2026-12-06-synthetic-claims-source-design.md` |
| Field risk routing (owner, 2026-12-05): the design is approved with the staged, reviewer-minutes-first approach, and every field of the effective condensed schema counts as a key field | Settled; Part A is PR #92, Part B (the offline study) follows; any paid run needs the owner's approval | #91 on #54, `docs/plans/2026-12-05-field-risk-routing-design.md` |
| OpenRouter is the default provider (owner, 2026-12-07): a run spec that names no backend gets the `openrouter` profile; the Dojo still scores a run by the backend label its header records | Decided; on `main` in v0.2.0 (#124, `bf20460`) | `config/backends/default.yaml`, `config/backends/openrouter.yaml` |
| The price log covers every evaluated model and every decision model (owner, during D5 part 2a; the date 2026-12-07 is inferred from the branch): every chat and Decisions API model the sandbox evaluated or configured is priced, skipped with a reason or flagged `not_in_catalog`, never dropped | Decided; on `main` in v0.2.0 (#124, `bf20460`) | `config/prices/evaluated-models.yaml`, `config/prices/token-prices.v2.yaml` |
| The matching-right period's exact term `none` is renamed `no_matching_right` (owner, 2026-12-08): `none` is a null word, so its label was skipped as empty and never scored | Settled; on `main` in v0.2.0 (#123, `c8f737b`); Task 3's vocabulary and Task 9's contract use the new term | `packages/dojo/src/mailroom_dojo/field_scoring/plugins/ordinal.py`, `packages/dojo/docs/score-changelog.md` |
| Every experiment first runs as a `qwen/qwen3.7-flash` smoke test of the full pipeline, with `openai/gpt-6-luna-decisions` as the decision reviewer, the newest staged labels (rc.19) and core fields v2 (owner, 2026-12-09) | Settled; applied in the sandbox's run specs | `local-mailroom-sandbox` `config/runs/core-only-step1-dev.yaml`; `docs/plans/2026-12-10-live-run-launcher-design.md` |
| Live runs from this workspace: build the launcher's run commands now, with a temporary `sandbox-bridge` backend driving a pinned sandbox checkout, then the engine's `native` backend (owner, 2026-12-10, "bridge first, then native") | Decided; ADR-0029 proposed; LR1 (C1 on #75) is PR #131; LR2 to LR6 not started | `docs/adr/0029-live-runs-start-through-a-sandbox-bridge-before-the-engine.md`, `docs/plans/2026-12-10-live-run-launcher-design.md` |
| Grounding in the Dojo audit (owner, 2026-12-07, decision card): the span-first exact rule replaces "70% of tokens anywhere": a value with a cited span must appear in that span; others need an exact or close phrase match. Fine-tuning a grounding model may train on pool and dev silver spans; calibration fits cut-offs on gold and ground truth only; held-out stays out | Document-level half built for the seven entity-name fields (`audit.phrase_fields`, cut-off 0.94 and its search limits in the profile, provisional; the fit is to be re-run with the corrected scripts before the owner confirms 0.94) on `main` in v0.2.0 (#113, `e2d2b82`); the span half waits until predictions carry evidence spans; the fine-tuned model is measured outside the repository | `config/clients/mailroom-dataset/scoring.yaml`, `docs/label-roadmap/2026-12-07/`, #52 |

## Gotchas

- **The pinned Hub text lacks the email headers.** `profile.yaml` pins `ccd040f6`; the Hub
  branch `correspondence-headers-v9.3` (`cb1e8c98`, untagged) puts the header back on the 1,000
  emails and changes nothing else but their hashes and token estimates (measured 2026-12-06).
  Until R0 re-pins it, every correspondence score reads text without sender, recipients or date
  (synthetic claims design, section 3.8).
- **The Hub already publishes `source_corpus`, `group_role` and `matter_id`.** 23 emails carry
  `group_role: correspondence`; the next Hub import through the v2 importer carries them, and
  `document-roles.yaml` must list every role the Hub uses or the gate fails. Only `verify` and
  `coverage` (with `--document-roles`) read that file so far; the evidence report, derivation,
  the EDA and `labels_report.py` load without it and fail on any role until R0, step 0, wires it in.
- **Any edit to `config/clients/mailroom-dataset/scoring.yaml` re-versions every schema
  lineage.** The field evidence report pins that file's sha256 and every lineage pins the
  report's, so `derive_schemas.py --check` goes stale on all 62 with no field changed (seen
  2026-12-06). Land a scoring profile change with a schema round on #21, not on its own.
- **The PR body footer.** From a cloud thread, every PR or issue body write through `gh api`
  (and every other route through the cloud proxy) gets the tool's footer appended server
  side; no API call removes it, and a body PATCH may be refused outright. Write the body once
  from a scratch file. The guard skips that one exact footer line in a PR description
  (ADR-0021, on `main` since #63); never write a footer yourself, and never let a PR body
  become a squash or merge message. An owner statement that the footer may also stay on issue
  bodies has no repository record yet (project chat, 2026-12-04); until one exists, follow
  `.claude/rules/roadmap-trackers.md`.
- **CircleCI does not report yet**, so the interim merge gate applies (`AGENTS.md`,
  section 12).
- **Merging a promotion PR deletes its source branch** while the repository setting
  "Automatically delete head branches" is on (seen 2026-12-07: merging #115 deleted `develop`,
  merging #116 deleted `staging`; both were recreated at `47e5f17`; again 2026-12-11:
  seconds after #132 and #133). Deleting `develop` also moved the open PRs based on it to
  `staging`. Until the owner turns that setting off, check
  `git ls-remote origin refs/heads/develop refs/heads/staging` and the open PRs' bases right
  after every promotion merge, recreate a deleted branch at its last head and move the PRs
  back to `develop`.
- **Tags and GitHub releases cannot be made from a cloud session** (HTTP 403, seen
  2026-12-11): the owner tags the release merge commit and publishes the release.
- **Inputs outside this repository**: the rc.19 label table is not in this repository; it
  lives in `mailroom-issues` at the commit `docs/label-roadmap/2026-12-04/README.md` pins.
  Say so rather than guess its contents (`.claude/rules/label-work.md`, "Snapshots and dated
  working folders").

## In flight

This file does not track status. The status of record is the trackers' "Live work: in
progress, do not start" tables (#21 schemas, #25 labels, #37 MCP gateway, #52 Dojo
refactor) and the #45 evidence map (shipped work with its PR and squash commit, open work
with its owner); `.claude/rules/roadmap-trackers.md` (on `main` since #34, `dde66ba`) says
how to read and claim them. Check GitHub's open PRs too (`.claude/rules/parallel-work.md`).

The **promotion pipeline (ADR-0021, on `main` since #63) is live since 2026-12-07**: `develop`
exists, feature PRs target it, and `develop` is promoted to `staging` and `staging` to `main` by
merge commit. The first release through it is v0.1.0 (`47e5f17`, tagged); the second is v0.2.0 (#132 to `staging`, #133 to `main`, merge commit `d52856f`, tagged 2026-12-11). ADR-0021 owner actions still open: 1 (CircleCI reports on commits, with a read-only `GITHUB_TOKEN`), 3 (`develop` the default branch), 4 (protect `main`, `staging` and `develop`: today ruleset `28712359` covers only `~DEFAULT_BRANCH`, so retarget it to the three branches by name before step 3), 5 (rebase merging off, default merge messages, the `hotfix` label) and 6 (CircleCI "Only build pull requests"); action 2 (create `develop` and `staging`) is done. Also outside ADR-0021: turn off "Automatically delete head branches" (the gotcha above).

## Updating this file

- **When:** in the same PR as the change it records (a ruling made or settled, a preference
  stated, a gotcha found, a PR merged that changes a line here), or in a small PR of its own.
- **How:** edit the line in place and keep it short; give every fact its source (an issue, PR,
  ADR, commit or file) and every ruling its date. Move the "Last updated" line to the
  `origin/main` commit you checked. Once a fact is recorded on `main` in a rule, ADR or doc,
  shrink its line here to a pointer. Delete lines that are no longer true; git keeps the
  history. Stay under about 150 lines.
- **Never** put secrets, people's names or handles, document text, label values, machine
  paths or any session link here (`CLAUDE.md`, "Hard rules"). Say "the owner".
- **Conflicts:** two threads often edit this file at once. Keep both sides' lines, re-check
  each against its source, and keep the newest "Last updated".
- The project's cloud memory store, where one exists, is a separate copy for that tool; this
  file is the one every agent and tool can read.
