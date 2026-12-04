# tools/wiki: the knowledge-wiki tooling

Builds and checks `knowledge/`, the repository's LLM-maintained wiki and its knowledge
graph. The conventions and the three workflows (ingest, query, lint and graph) are in
[`knowledge/_meta/SCHEMA.md`](../../knowledge/_meta/SCHEMA.md).

| File | What it does |
|:---|:---|
| `build_wiki.py` | Ours. Reads the committed docs, packages, requirements R1 to R10, glossary terms and desk tasks from a git ref and writes the generated pages (`sources/`, `entities/`, `concepts/`) and `_meta/index.md`. Deterministic: two runs over one ref give byte-identical pages. Never touches `synthesis/`, `_meta/log.md`, `_meta/SCHEMA.md` or `_meta/graph/`. |
| `wiki.py` | Ours. Runs the vendored linter and graph builder from the repository root with this repository's paths. |
| `vendor/research-superpowers/` | Third-party, MIT, unchanged: `lint-wiki.py`, `wiki-to-graph.py`, Cytoscape.js and the frontmatter schema. See its `README.md`. |

```bash
git fetch origin main                       # make wiki never fetches
make wiki                                   # regenerate from origin/main, lint, rebuild the graph
make wiki WIKI_REF=HEAD                     # the same from another committed ref
make wiki-check                             # lint and the generator tests; changes nothing
.venv/bin/python tools/wiki/wiki.py graph stats            # graph queries (also neighbors, path, relations)
.venv/bin/python -m pytest -q tests/test_knowledge_wiki.py tests/test_wiki_generator_rules.py
```

`tests/test_knowledge_wiki.py` checks determinism, the kept and rewritten files, and broken
links; `tests/test_wiki_generator_rules.py` checks the evidence rules, the safety scan and
input errors on a synthetic repository. `build_wiki.py` exits 0 when it wrote the pages, 1
with a one-line error when an input cannot be used (a bad ref, a file that is not UTF-8, a
`pyproject.toml` that is not TOML, synthesis frontmatter that is not YAML, two inputs that
make the same page slug) and 2 when the safety
scan finds a session link or a machine path in what it would write; in both error cases it
writes nothing.

The scripts need only the standard library, PyYAML and git. No network, no model call.
This folder is not under `mypy --strict` (only the paths in `[tool.mypy] files` are); ruff
checks our two scripts and skips `vendor/`.
