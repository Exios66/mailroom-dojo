<!--
Docs PR: a spec, plan, ADR, test strategy, README or agent guidance. An executive summary,
never a transcript: no direct quotes, names, handles, credentials or local paths, and no
claude.ai link, session trailer or tool footer anywhere (.claude/rules/pr-flow.md).
-->

## What this document decides or records

<!-- The decision, plan or rule, in two or three sentences. Which requirement (R1-R10) or stage it serves. -->

## Documents changed

<!-- path - one line on what changed -->

-

## Truth check

<!-- Every path, count, command and version named in the changed text, checked. -->

Commit: `<short sha>`

| Named in the text | Exists / ran | How checked |
|:---|:---|:---|
| `<path or command>` | yes / marked "(after PR #N merges)" / marked unverified | `<command and result>` |

- **Session links:** `CIRCLE_PULL_REQUEST=<this PR's URL> bash .circleci/check_no_session_links.sh` -> `<exit code>`; title and body read back after the last edit
- **Layout map:** every new folder has a line in the README map (or "no new folder")

## Decisions left to the owner

<!-- Open questions this document raises, or "none". -->

## Not verified

<!-- Facts you could not confirm and why. "Nothing" is a claim too. -->

## Review log

- Review, fresh context (`pre-pr-reviewer` or `adversarial-reviewer`, `<model, effort>`, on `<sha>`): `<READY / FIX FIRST, or ACCEPT / ACCEPT WITH FIXES / REJECT>`, `<N>` findings (`<B>` BLOCKING, `<M>` MAJOR, `<m>` MINOR)
- Fixes verified by the orchestrator: `<finding -> fix commit, red-then-green test (or, for a docs fix, the probe re-run), gates re-run on <sha>>` or `none needed`
- Second review: `<not needed / reason (design change or more than about 150 lines), model, effort, result>`

## Risks, rollback and follow-ups

<!-- What could go wrong, how to undo it (usually: revert the squash commit), and any follow-up PR or issue. Short. -->

## Cross-repo and downstream impact

<!-- Does this change what the older repos or their users must do? "None" and why. -->

## Squash-merge message

```text
```

## Checklist

- [ ] Every path, count and command named exists, was run, or is marked unverified or "(after PR #N merges)"
- [ ] Facts repeated on other pages were updated there too
- [ ] `CHANGELOG.md` has this PR's line under `[Unreleased]`, with the PR link (ADR-0024)
- [ ] Links and anchors resolve
- [ ] Knowledge wiki: the page `.claude/rules/wiki-upkeep.md` names for this change is updated, or no wiki page is affected
- [ ] Roadmap step: `<tracker #N and the step>`, not owned by another thread in its live-work table; on merge its tracker gets an entry (PR, squash sha, pinned links, gate evidence; `.claude/rules/roadmap-trackers.md`). Or: not a roadmap step
- [ ] No session links or Claude Code footers in commits or this description
- [ ] Squash-merge message drafted above
