---
title: Wiki schema and workflows
type: synthesis
created: '2026-12-03'
updated: '2026-12-03'
status: draft
author: llm
summary: How the knowledge wiki is laid out, the page conventions, and the ingest, query and lint workflows.
---

# Wiki schema and workflows

The rules every agent (and person) follows when reading or maintaining `knowledge/`. Read
this page before you change anything in the wiki.

## The pattern

An LLM-maintained wiki in three layers:

1. **Raw sources**: the repository's own committed docs and code. They are immutable *to
   the wiki*: no wiki operation edits them. A wrong fact is fixed in the source doc (in its
   own PR), then re-ingested.
2. **The wiki**: interlinked Markdown pages under `knowledge/`. One layer is generated from
   the sources; one layer (synthesis) is written by an agent.
3. **This schema**: the conventions and workflows below.

Two special files: [[index]] (the catalog of every page with a one-line summary, by
category) and [[log]] (an append-only record of ingests, queries, lint passes and graph
builds).

## Layout and what may be edited

| Path | What | Written by | Hand-edit? |
|:---|:---|:---|:---|
| `sources/` | one page per committed Markdown document (`src-` slugs) | generator | never |
| `entities/` | packages (`pkg-`), planned packages (`planned-`), config areas (`cfg-`), label snapshots (`labels-`) | generator | never |
| `concepts/` | requirements (`req-r1` to `req-r10`), glossary terms (`term-`), review-desk tasks (`task-desk-`) | generator | never |
| `synthesis/` | overview, architecture and analysis pages (`syn-` slugs) | an agent, reviewed by a person | yes |
| `_meta/index.md` | the catalog | generator | never |
| `_meta/log.md` | the history | appended by whoever ran the operation | append only |
| `_meta/SCHEMA.md` | this page | an agent or a person, in a PR | yes |
| `_meta/graph/` | `graph.json`, `graph.graphml`, `GRAPH_REPORT.md`, `graph.html` | graph tool | never |

The generator (`tools/wiki/build_wiki.py`) deletes and rewrites `sources/`, `entities/`,
`concepts/` and `_meta/index.md` on every run, and never touches the rest. The graph tool
reads every page outside `_meta/`, so `_meta/` pages are not graph nodes.

## Page conventions

- **Slug** = file name without `.md`, lowercase, words joined by `-`, with the prefixes
  above. Slugs are unique across all folders, because links resolve by slug.
- **Frontmatter** (validated against
  `tools/wiki/vendor/research-superpowers/schema/knowledge-frontmatter.schema.json`):
  required `title`, `type` (`source`, `entity`, `concept`, `synthesis`), `created`,
  `updated` (ISO dates), `status` and `author`. Optional: `tags`, `sources` (a list of
  links to source pages), `relations` (below). Generated pages add `generated: true` and
  `repo_path`; source pages carry a `bibkey` only because the schema requires one (there
  is no bibliography). Synthesis pages carry `summary`, the one line the index shows.
- **status**: every page starts `draft`. Only a person moves a page to `review` or
  `stable`; an agent never promotes its own page.
- **author**: `llm` for generated pages (the schema has no value for a script;
  `generated: true` tells them apart) and for agent-written synthesis; `mixed` once a
  person edits an agent's page; `human` for a page a person wrote.
- **Links**: a double-bracket wikilink names an existing slug, for example
  [[syn-workspace-overview]]. `relations` entries carry `target`, `type`, `confidence`
  and a one-line `because`.

## No invented edges

- Every generated link and relation comes from evidence in the committed files: a
  Markdown link or backticked path that resolves, an `ADR-000N` or `R<N>` reference, an
  import, a pyproject dependency, a "Serves" line near the top of a doc, or a table whose
  rows start with `R<N>` under a heading containing the whole words "requirement served",
  "requirements served", "traceability" or "serves". Its reason is written next to it. A name inside a file name or path is not evidence: the spec table's
  "Where" cell counts a package only as a word, outside backticks and paths.
- A heuristic edge is marked `confidence: inferred`. Today that is the `mentions` edges
  (a phrase such as "the engine" with no import name), the `documents` edges where a
  plan, ADR, hand-off or test strategy names a package in its first lines but not in its
  title or first paragraph (it may be a package the doc uses, not its subject), and the
  `serves` edges to requirements a "Serves" line names only in a parenthetical that calls
  them indirect. When one pair has both, extracted evidence replaces the inferred guess.
  The lint reports the inference rate.
- A pair can carry an inferred relation and a wikilink at once, when the wikilink has its
  own evidence: an inferred `documents` edge's doc does name the package (the wikilink
  says "names the package"), and an indirect `serves` edge's doc does name the requirement
  ("requirement reference"). The wikilink states only that the name appears; the relation
  carries the inferred claim. `graph neighbors` lists each neighbour once, by the first
  edge it meets, which is the wikilink; use `graph relations --confidence inferred` (or
  `--type`) to see the typed edge.
- In synthesis prose, anything inferred rather than read is labelled "Inferred:", and a
  link it infers goes into the page's `relations` with `confidence: inferred`, so the
  inference rate counts it, and is named in the text without a wikilink (a wikilink would
  add an extracted edge for the same pair). Each synthesis page links the source pages it drew on, in
  `sources` and in the text.

## Public repository: what may appear

Only our own project prose and synthetic or sample data. Never text from a real client
document, people's names beyond what the committed docs already carry, tokens,
credentials, machine paths or agent session links. The generator replaces machine paths
and session links (the repository guard's own pattern: any Claude link, a session id or
trailer, the tool footer) in quoted text, titles and relation reasons. It renders every
page in memory and scans it before writing; if anything is still found (a file path is
never rewritten), it exits with status 2, names the pages and writes nothing. An input it
cannot read stops it with status 1 and a one-line error, also before writing: a ref git
cannot read, a file that is not valid UTF-8, a `pyproject.toml` that is not valid TOML, a
synthesis page whose frontmatter is not valid YAML, or two inputs that make the same slug.
Source slugs drop a leading `docs/`; when two documents would share a slug (`README.md`
and `docs/README.md`), each of them uses its full path (`src-readme`,
`src-docs-readme`), and every other slug stays as it was.

## Workflows

Run from the repository root with the workspace virtual environment (`make install`).

**1. Ingest (regenerate).** After docs or packages change on `main`:

```bash
git fetch origin main              # make wiki reads origin/main as it is locally; it never fetches
make wiki                          # build pages from origin/main, lint, rebuild the graph
make wiki WIKI_REF=HEAD            # or from another committed ref
```

Then read the generator's digest (pages, relations, pages with no incoming edge), check
the synthesis pages that link to changed sources
(`.venv/bin/python tools/wiki/wiki.py graph neighbors <slug>`), update them and bump their
`updated` date, and append an `ingest` entry to the log with the ref and its short sha.

**2. Query.** Start at [[index]], follow links, or ask the graph:

```bash
.venv/bin/python tools/wiki/wiki.py graph neighbors pkg-record --depth 2
.venv/bin/python tools/wiki/wiki.py graph path pkg-desk req-r6
.venv/bin/python tools/wiki/wiki.py graph relations --type serves
.venv/bin/python tools/wiki/wiki.py graph search seal
```

Answer with the pages you used. An answer worth keeping becomes a new synthesis page
(`status: draft`); log the query either way.

**3. Lint and graph.**

```bash
.venv/bin/python tools/wiki/wiki.py lint      # must end "Total: 0 issue(s) found"
.venv/bin/python tools/wiki/wiki.py graph     # rewrites _meta/graph/
.venv/bin/python tools/wiki/wiki.py graph stats
make wiki-check                               # lint plus the two wiki test files
```

The linter is a research-wiki tool: its advisory sections (section maps, key-claim counts,
authority and vocabulary IDs, a PDF library, manuscript gates) do not apply here and do
not count. Only the issue total does. No gate fails when the wiki is older than the docs;
compare the last `ingest` sha in the log with `git rev-parse --short origin/main`.

## The log

Append only; never rewrite an entry. Each entry starts with a heading of this shape, so
`grep '^## \[' knowledge/_meta/log.md | tail -5` lists the latest:

```text
## [YYYY-MM-DD] <ingest|query|lint|graph|synthesis> | <short title>
```

followed by a few bullet lines: the ref and sha, the counts and the result.

## Tooling and licence

`tools/wiki/build_wiki.py` and `tools/wiki/wiki.py` are ours. The linter, the graph
builder, Cytoscape.js and the frontmatter schema are vendored unchanged from the
research-superpowers plugin (MIT) under `tools/wiki/vendor/research-superpowers/`, with
the licence and an attribution README. The graph exports are produced by its
`wiki-to-graph.py`.
