# Project memory

A running catalog of what agents working in this repository need to know and cannot read
off the code: the owner's standing preferences, rulings and their status, gotchas, and where
to find the open work. Read it at the start of any task here, alongside the knowledge wiki. It is a memory, not a source of truth: the docs, ADRs, issues and code it
points to win, so check a line against its source before you act on it.

Last updated: 2026-12-05, at `origin/main` 2b94334.

## Goal

The current push: finish the next labeling pass, record its review and clarification rounds
on the label repair tracker (#25), and feed the results into the core entity extraction
schema design (#21; `knowledge/synthesis/syn-core-extraction-schemas.md`).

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
- **Progress goes on the roadmap tracking issues** (#21 schemas, #25 labels), by editing the
  body. The owner leaves the tool footer on those issue bodies as it is (2026-12-04): say
  which issue carries one, but do not ask for its removal.
- **Hand-write every squash message** (title ending in `(#N)`, a short body); never take
  GitHub's default. Squash is the rule today; merge commits come only with the promotion
  pipeline, once ADR-0021 is accepted (see "In flight").
- **Ask before pushing or opening a PR** unless the owner's request already says to.
- **Fallback work** when every open step is owned by another thread: align the generator in
  the separate `ideal-claims-machine` repository (outside this workspace) to fill the insurance label gaps, or the MCP review
  gateway (draft design in PR #17).

## Rulings (status as of the date above)

| Ruling | Status | Where |
|:--|:--|:--|
| `heldout_min_labelled` 10 | Kept as the current default (owner, 2026-12-04; stated in the project chat, no repo record yet) | `config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml` |
| `family_member_quorum` 0.67 | Kept as the current default (as above) | same file |
| Insurance auto `adjuster` stays `proposed`, out of the auto schema, until the owner signs off its rationale (an agent never signs) | Kept as the current default (as above) | PR #29, `docs/handoff/2026-12-04-schema-lineages.md` |
| Sign-off format: `signed_off: YYYY-MM-DD`, date only, as the code takes it; the PR #22 plan's initials plus date is not adopted | Kept as the current default (as above) | PR #29, `packages/labels/src/mailroom_labels/extraction_schema.py` |
| Owner review outside a gate round counts as silver (#25, ruling 2) | Pending the owner's confirmation; repository rules already read it as silver | #25, `.claude/rules/label-work.md` |
| Promotion-candidate rule (#25, ruling 1) | Pending | #25 |
| Subclass adds keep the held-out replication test, the one sanctioned held-out use (owner, 2026-12-04) | Settled; the rule text is PR #69, not merged | #25, `config/clients/mailroom-dataset/extraction-schema/derivation-rules.yaml` |
| Drop `instrument_kind` from the sandbox's core field list (#25, ruling 3) | Pending | #25 |

## Gotchas

- **The PR body footer.** From a cloud project thread, every PR or issue body write through
  `gh api` (and every other route through the cloud proxy) gets the tool's session-link
  footer appended server side; no API call removes it, and a body PATCH may be refused
  outright. Write the body once from a scratch file and keep a copy in the project's shared
  files. The owner accepts the footer on the PR page (2026-12-04): **do not ask the owner to
  delete it**, on a PR or an issue. It must never reach a squash message, and the merge still
  needs the owner's go-ahead. The promotion pipeline work adds a guard exemption for that
  exact footer line (ADR-0021, in flight); until it lands, the PR-text check of
  `.circleci/check_no_session_links.sh` fails on the footer, so note that in the PR's
  evidence instead of asking for removal. The owner chose this on 2026-12-04, after the
  footer steps in `CLAUDE.md` and `.claude/rules/pr-flow.md` step 0 were written; PR #63
  (ADR-0021) brings those files in line.
- **CircleCI does not report yet**, so the interim merge gate applies (`AGENTS.md`,
  section 12).
- **Inputs outside this project's GitHub access**: the rc.19 label cut lives in a repository
  this project cannot read (`docs/label-roadmap/2026-12-04/README.md`); say so rather than
  guess its contents.

## In flight

This file does not track status. The status of record is the trackers' "Live work: in
progress, do not start" tables (#21 schemas, #25 labels, #37 MCP gateway, #52 Dojo
refactor) and the #45 evidence map (shipped work with its PR and squash commit, open work
with its owner); `.claude/rules/roadmap-trackers.md` (on `main` since #34, `dde66ba`) says how to read and
claim them. Check GitHub's open PRs too (`.claude/rules/parallel-work.md`).

One coming rule change a newcomer should know about: the **promotion pipeline (ADR-0021:
accepted on the branch of PR #63, which is not merged; `docs/adr/README.md` on `main` reserves
0021 for it; the owner's cutover has not happened)** would land feature PRs on
`develop`, then promote `develop` to `staging` to `main` by merge commit, with hotfixes into
`main` only under the owner's `hotfix` label. None of this applies until the ADR is accepted
and `git ls-remote origin refs/heads/develop` prints a line; until then base work on
`origin/main` and squash-merge.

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
