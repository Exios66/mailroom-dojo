# Vendored: research-superpowers wiki tools

Third-party files, copied **unchanged** from the research-superpowers plugin, version
0.41.1 (`templates/research-project-template/`), published at
<https://github.com/leiverkus/research-superpowers> under the MIT licence. The licence text
is in [`LICENSE`](LICENSE) and must stay with the files. The folder mirrors upstream's
layout (`scripts/`, `scripts/vendor/`, `schema/`), so the scripts find their own vendored
library without changes.

| File | What it does | sha256 |
|:---|:---|:---|
| `scripts/wiki-to-graph.py` | Builds `graph.json`, `graph.graphml`, `GRAPH_REPORT.md` and `graph.html` from the wiki; also answers queries (`stats`, `neighbors`, `path`, `relations`, ...) | `387b1e72c2a0549b8fca02aa7f0db4b1dffafe91d9adbd27c4f934e2368407fc` |
| `scripts/lint-wiki.py` | Checks frontmatter against the schema, broken wikilinks, orphans, duplicate slugs and relations | `c1324a7f05740fa42c906721cc6996865e0fae974083f708dd6e7375a88f011d` |
| `scripts/vendor/cytoscape.min.js` | Cytoscape.js 3.30.4 (MIT, The Cytoscape Consortium; its notice is the file's header), inlined into `graph.html` | `1bb5340e549511e111b31e5684872c949ad33d40ea5dba0ad8e7d90c62c7b3b9` |
| `scripts/vendor/README.md` | Upstream's note on the vendored library | `66a7a22ae3429b13f278989af44c5d3c7d4da7cf3a344e200ca0da295532a9a7` |
| `schema/knowledge-frontmatter.schema.json` | The page frontmatter schema the linter validates against | `f8e11b7e8ee71843d4807db60b3454b6912e314ca5b409de6cd34d60105068bb` |
| `LICENSE` | Upstream's MIT licence | `7ec7968b97a3d367886f79f258eb0afcc22e05f2b9b8e162a6fe5608692bc024` |

Rules:

- Do not edit these files. Run them through `tools/wiki/wiki.py`, which supplies this
  repository's paths (the schema location) instead of patching the scripts.
- ruff and codespell skip this folder (`pyproject.toml`); it is not under mypy.
- To update, copy the newer upstream files over these, keep `LICENSE`, update the version
  and the hashes above (`sha256sum`), and rebuild the graph with `make wiki`.
- Upstream features this repository does not use (a shared PDF library, BibTeX checks,
  manuscript gates) report "not configured" or "not applicable" and change nothing.
