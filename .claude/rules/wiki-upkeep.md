# Knowledge wiki: the resource reference, kept current

`knowledge/` is the map of this repository: which document, package, config area, label
snapshot, requirement, term and open branch relates to which. Every agent uses it as its
first resource reference, and every agent that changes what it describes keeps it current.
The full workflows are in `knowledge/_meta/SCHEMA.md`.

## Use it first

- Before you read widely, start at `knowledge/_meta/index.md`, the synthesis page for your
  area (`knowledge/synthesis/`), or the graph:
  `.venv/bin/python tools/wiki/wiki.py graph neighbors <slug>`.
- For work not on `main` yet (open pull requests, unmerged branches) read
  `knowledge/synthesis/syn-work-in-progress.md`; for the extraction schemas and where each
  version lives, `knowledge/synthesis/syn-core-extraction-schemas.md`.
- The wiki is a map, not the truth: the docs and code it points to win. Check a branch's
  head sha before you rely on a line about it.
- A brief to a subagent names the wiki pages for its slice, so it does not re-discover them.

## Keep it current

- **Regular check**, at the start of every task that will open a pull request and at least
  weekly while work is active: `git fetch origin` (every branch), compare the last ingest
  sha in `knowledge/_meta/log.md` with `git rev-parse --short origin/main`, run
  `make wiki-check`, and compare `syn-work-in-progress.md` with the open pull requests and
  their head shas as GitHub lists them (the command is in the SCHEMA), never with local
  refs alone. `make docs-sync DOCS_SYNC_ARGS=--github` runs the ingest and work-in-progress
  comparisons in one go (the `docs-sync` skill, `.claude/skills/docs-sync/SKILL.md`). Repair what is stale or broken and append a `lint` entry to the log (SCHEMA,
  "Keeping the wiki current").
- **On events:** a pull request opened, merged or closed, a schema version or rollout step
  finished, or a cited doc moved: update the page the SCHEMA's table names for that event,
  in the same pull request when it can be. Shipped roadmap work also goes onto its tracker,
  its roadmap tracker, with its evidence (`.claude/rules/roadmap-trackers.md` lists them); #21's round log and
  pinned links are where the sandbox maintainers look.
- **Repairs:** never hand-edit generated pages or graph exports; fix the source or the
  generator and re-ingest (`git fetch origin main`, then `make wiki`). Synthesis pages are
  edited by hand, stay `status: draft` until a person reviews them, and label anything
  inferred.
- Subagents report wiki drift in their open questions; the orchestrator repairs it.
- Same rules as everywhere: no session links, machine paths, document text, names or
  secrets in any page. The generator's safety scan covers only the pages it writes; for
  synthesis pages, `SCHEMA.md` and the log, the session-link guard
  (`bash .circleci/check_no_session_links.sh`) is the check, and machine paths and names
  are yours to keep out.
