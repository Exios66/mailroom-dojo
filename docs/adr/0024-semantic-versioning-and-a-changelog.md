# ADR-0024: Releases are semantic versions with a changelog, suggested by a change count

**Status:** Accepted
**Date:** 2026-12-05
**Deciders:** JJB (owner request of 2026-12-05: a dedicated changelog under semantic
versioning, an automatic release suggestion from a count of changes, and the v0.0.1
pre-release)
**Design:** none; this record is the design, and `.claude/rules/promotion-flow.md` is its process
**Related:** [ADR-0021](0021-development-staging-main-promotion.md) (amended: its release
tag format); `CHANGELOG.md`; `scripts/suggest_release.py`; `config/release/policy.json`

## Context

More than forty pull requests landed on `main` without a version or a changelog. To learn what changed
between two points a reader had to walk the commit log, and there was no named point to roll
back to. ADR-0021 planned a date tag (`vYYYY.MM.DD`) on each release, but a date says only
when a release happened, not how much it changed or whether it breaks anything, and nothing
said when a release was due: releases would happen when someone remembered.

## Options

1. **Date tags, as ADR-0021 has them.** Simple, but a date carries no compatibility signal,
   and nothing records what each release holds.
2. **Semantic versions cut by hand.** The version says how big the change is, but a release
   still happens only when someone remembers, and a changelog written at release time from
   memory misses things.
3. **Semantic versions, a changelog every pull request writes into, and a script that counts
   the changes since the last tag and suggests the next version.** Chosen.

## Decision

1. **Versions.** Releases follow [Semantic Versioning 2.0.0](https://semver.org/spec/v2.0.0.html):
   a tag `vMAJOR.MINOR.PATCH` on the commit on `main` that carries the release.
   The first is `v0.0.1`, a pre-release, published on GitHub marked as one. Every 0.y.z
   version is a pre-release in the semantic versioning sense (anything may change); 1.0.0 is
   the owner's call and is never suggested automatically. The workspace version is the tag;
   the package versions in each `pyproject.toml` stay as they are for now (aligning them with
   the release is a follow-up).
2. **Bumps.** From conventional-commit squash subjects: a breaking change (`type!:` or a
   `BREAKING CHANGE:` line) is a major bump, a `feat` a minor bump, and a `fix`, `perf`,
   `refactor` or `revert` a patch bump; a release of docs, tests and chores alone is a patch
   bump. While the major version is 0, a breaking change bumps the minor version. The type
   lists live in `config/release/policy.json`.
3. **The changelog.** `CHANGELOG.md` at the root, in the
   [Keep a Changelog 1.1.0](https://keepachangelog.com/en/1.1.0/) format. Every pull request
   adds one human-readable line under `## [Unreleased]` (area in bold, what changed and why it
   matters, a link to the pull request). A release moves those lines under
   `## [X.Y.Z] - YYYY-MM-DD` with a short summary.
4. **The release suggestion.** `scripts/suggest_release.py` (`make release-check`) counts the
   non-merge commits on `HEAD` since the highest version tag in the repository, sorts them into breaking, feature, fix and
   other, and suggests the next version once any threshold in `config/release/policy.json` is
   met: one breaking change, five features, or twelve changes in all (provisional, in the
   threshold registry under `policy.release.*`). With `--check-changelog` it lists every
   merged pull request the unreleased part of the changelog misses, with a draft line, and
   exits 1. The count restarts at every release, patch releases included: "since the last
   release" is read as the last tag of any kind, so each suggestion covers exactly the
   changes a new tag would hold. The highest tag is taken from every tag, not only those on
   `HEAD`'s history, because after the cutover the tag sits on the merge commit into `main`,
   which `develop` never contains. After every merge, the orchestrator runs it on the
   updated branch and puts a `RELEASE SUGGESTED` result to the owner
   (`.claude/rules/pr-flow.md`, step 7).    CI also runs it on every build, as a passive notice
   that never fails the build, so one thread's missing line cannot turn another thread's
   build red; the release step runs it strictly. The CI job fetches tags first and skips
   the count when that fetch fails, rather than counting from whatever tags the checkout
   already has.
5. **Where releases are cut.** Before the ADR-0021 cutover, a release is cut on `main`
   directly: a pull request that moves `[Unreleased]` under the new version, then the tag on
   its squash commit. After the cutover, the version heading is written by a pull request into
   `develop` just before the candidate is promoted to `staging`, and the tag goes on the merge
   commit of `staging` into `main`. A hotfix is its own patch release.
   Either way the tag needs the owner's go-ahead. This replaces ADR-0021's date tag.
6. **Rollback.** Rolling back means checking out or branching from a release tag; a fix for a
   bad release is a new patch release, never a moved tag. A pushed tag is never moved or
   deleted without the owner.

## Consequences

- Every release has a version that says how big it is and a changelog section that says what
  it holds; a rollback target is one tag away.
- Each pull request writes one more line, in a file every pull request touches.
  `CHANGELOG.md` joins the conflict-prone files in `.claude/rules/parallel-work.md`: keep
  both sides' lines.
- A pull request whose line was forgotten is caught at the latest when the next release runs
  the strict check, which prints a draft line to fix it.
- The thresholds (1, 5, 12) and where the version is cut after the cutover are defaults
  chosen with this record, not owner rulings; the thresholds are provisional entries in the
  threshold registry, changed with a reason like any other, until a few releases show the
  real pace.
- ADR-0021's status line notes this amendment; its date-tag sentence is superseded.
