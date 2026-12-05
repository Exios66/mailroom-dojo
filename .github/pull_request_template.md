<!--
Executive summary, never a transcript: no quotes of the requester, no names, handles,
credentials, local paths or document text. No claude.ai link, session trailer or tool
footer anywhere (.claude/rules/pr-flow.md, step 0). Docs-only or stage-gate PR: use a
named template in .github/PULL_REQUEST_TEMPLATE/. Delete the hints you do not need.
-->

## Executive summary

<!-- Three lines at most: what changes, why now, and what a reviewer must decide. Link the issue or plan task (Fixes #N, Part of #N). -->

- **What:**
- **Why:**
- **Decision needed:** none

## Blast map

<!--
Where this PR can break things, so review effort goes where the risk is. Fill each row; "none"
is a claim. Risk: low (docs, tests), medium (code behind a test), high (record schema,
scoring, labels, governance guard, anything a run or score reads).
-->

| Area | Touched | Risk | What a reviewer should check |
|:--|:--|:--|:--|
| Packages (`record`, `labels`, `dojo`, `desk`, `common`, `dictionaries`) | | | |
| Config and labels (`config/`, `labels/`: hashed into runs) | | | |
| Record schema or stored runs | | | |
| Scores and gate numbers (Dojo output, reports) | | | |
| Governance (`.claude/`, `.github/`, `.circleci/`, `tools/governance/`, bot configs) | | | |
| Docs, ADRs, wiki (`docs/`, `knowledge/`) | | | |
| Other repositories (sandbox, `llm-mailroom`, `llm-dojo-scoring`); "none" says why | | | |

**Start review at:** `<file or function>`. **Safe to skim:** `<generated files, fixtures>`.

## Evidence

<!-- Taken on the final commit, on a clean tree (.claude/rules/evidence-contract.md). Quote command, exit code and summary line. Long output goes in <details>. -->

Commit: `<short sha>`

| Gate | Command | Result |
|:--|:--|:--|
| Tests | `<each touched package's suite>` | `<N passed …>` |
| Failure detection (R8) | `<mutation or injected fault>` | `<test that went red>` |
| Regression (bug fix) | `<test name>` | red before, green after |
| Lint, types, spelling | `make lint`, `make typecheck`, `make spell` | `<exit codes, last lines>` |
| Governance | `PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider` | `<summary line>` |
| Wiki (if `knowledge/` changed) | `make wiki-check` | `<exit, last line>` |
| Session links | `CIRCLE_PULL_REQUEST=<this PR's URL> bash .circleci/check_no_session_links.sh` | `<exit>`; title and body read back |

<details><summary>Raw output</summary>

```text
```

</details>

## Not verified

<!-- What you could not check and why (real-model or paid paths, network-only checks). "Nothing" is a claim too. -->

## Review log

<!-- One fresh review per PR (.claude/rules/orchestration.md). -->

- Review (`pre-pr-reviewer` or `adversarial-reviewer`, model, effort, on `<sha>`): `<verdict>`, findings `<B BLOCKING / M MAJOR / m MINOR>`
- Fixes verified on `<sha>`: `<finding -> commit, red-then-green test or probe re-run>` or none needed
- Review bots (CodeRabbit, CodeAnt, Bugbot): `<valid findings fixed in <sha> / not valid, and why; a bot that hit a limit, skipped or never ran; lines added to docs/review-feedback/observations.jsonl>`

## Risks and rollback

<!-- What could go wrong after merge, how to undo it (usually revert the squash commit), follow-ups. -->

## Squash-merge message

<!-- Hand-written: title type(scope): summary (#N); body what and why, Fixes #N, optional Co-Authored-By. Nothing else. -->

```text
```

## Checklist

- [ ] Evidence taken on the final commit, on a clean tree
- [ ] Every behaviour change has a test, and one was shown to fail (R8); no test skipped or loosened to get green, and any deleted test names what still covers its behaviour
- [ ] Package boundaries hold; tuning lives in `config/` or `labels/`, not in code
- [ ] Docs, READMEs and the wiki page for this change match; every path and command named exists
- [ ] New files sit where `.claude/rules/file-organization.md` puts them; a new folder has a map line; a move updates every reference
- [ ] `CHANGELOG.md` has this PR's line under `[Unreleased]`, with the PR link (ADR-0024)
- [ ] No real model call, paid run or hosted write without the owner's go-ahead
- [ ] Roadmap step: `<tracker #N and the step>`, not owned by another thread in its live-work table; on merge its tracker gets an entry (PR, squash sha, pinned links, gate evidence; `.claude/rules/roadmap-trackers.md`). Or: not a roadmap step
- [ ] No session links or tool footers in commits, title or this description
