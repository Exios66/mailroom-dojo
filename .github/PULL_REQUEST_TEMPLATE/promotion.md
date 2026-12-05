<!--
Promotion PR: develop -> staging (release candidate) or staging -> main (release), per
.claude/rules/promotion-flow.md and ADR-0021. Merged with a merge commit, never squashed.
An executive summary, never a transcript: no direct quotes, names, handles, credentials,
local paths or document text, and no claude.ai link, session trailer or tool footer
written by you anywhere (.claude/rules/pr-flow.md).
-->

## Promotion

<!-- develop -> staging, or staging -> main. The heads promoted (short shas). -->

From `<branch>` at `<sha>` into `<branch>` at `<sha>`.

## What it carries

<!-- git log --oneline origin/<target>..origin/<source>: one row per PR. -->

| PR | Summary | Cross-repo impact | Depends on (stage gate, owner decision) |
|:---|:---|:---|:---|
| #N | | | |

## Combined review

<!-- What the single PRs could not show: contradictions between them, docs one made false, counts or versions stated twice. Defects go to fix PRs into develop, listed here. -->

## Evidence (on the merged result)

<!-- .claude/rules/promotion-flow.md, "Gate the merged result": the gates ran on the prospective merge of the source into the target, or on the source when the merged tree equals it. Re-gate if either head moves before the merge. -->

Source `<short sha>` into target `<short sha>`; merged tree equals the source tree: yes / no (gated on the prospective merge)

| Gate | Command | Exit | Last line |
|:---|:---|:---|:---|
| Whole local gate | `make check` | | |
| Governance tests | `PYTHONDONTWRITEBYTECODE=1 python -m pytest tools/governance/tests -q --import-mode=importlib -p no:cacheprovider` | | |
| Wiki | `make wiki-check` | | |
| Session links | `CIRCLE_PULL_REQUEST=<this PR's URL> bash .circleci/check_no_session_links.sh` | | |
| CircleCI | every job on the head, including `promotion-path` | | |
| Stage gates (release only) | the gate script on stored runs: numbers, method, sample size | | |

## Not verified

## Merge message (merge commit, hand-written)

```text
release-candidate: <date> (#N)      or      release: <date> (#N)

Carries #A, #B, #C.
```

## Checklist

- [ ] The base is the next branch on the path (`promotion-path` green)
- [ ] Both heads re-fetched just before the merge and still the ones gated
- [ ] Owner's go-ahead (always for a release into main)
- [ ] Into `staging`: `CHANGELOG.md` was cut to `## [X.Y.Z] - YYYY-MM-DD` on `develop` before this PR, and `python3 scripts/suggest_release.py --check-changelog` exits 0 (ADR-0024)
- [ ] Tag after a release into `main`, with the owner's go-ahead: the promotion's merge commit, `vX.Y.Z`, the newest `CHANGELOG.md` section, published as a GitHub release (marked pre-release while the major version is 0)
