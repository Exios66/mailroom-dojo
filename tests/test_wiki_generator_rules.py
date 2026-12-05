"""The wiki generator's evidence rules, safety scan and input handling, on synthetic repositories.

Each test builds a tiny git repository under ``tmp_path`` (no global or system git config),
runs ``tools/wiki/build_wiki.py`` on it and checks the exact typed relations it wrote, or
how it refused unsafe or unreadable input. Forbidden strings (session links, machine paths)
are assembled from parts so this file never matches the repository's own guards.
"""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
from collections.abc import Mapping
from pathlib import Path
from types import ModuleType

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
GENERATOR = ROOT / "tools" / "wiki" / "build_wiki.py"

DOT_AI = "claude" + ".ai"
PROJECT_LINK = "https://" + DOT_AI + "/project/0123abcd"
MACHINE_PATH = "/" + "home" + "/alice/work"

Relation = tuple[str, str, str, str]  # (source slug, type, target slug, confidence)


def load_generator() -> ModuleType:
    spec = importlib.util.spec_from_file_location("_build_wiki_under_test", GENERATOR)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def git_env(home: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(
        HOME=str(home),
        GIT_CONFIG_GLOBAL=os.devnull,
        GIT_CONFIG_NOSYSTEM="1",
        GIT_AUTHOR_NAME="Test",
        GIT_AUTHOR_EMAIL="test@example.invalid",
        GIT_COMMITTER_NAME="Test",
        GIT_COMMITTER_EMAIL="test@example.invalid",
        GIT_AUTHOR_DATE="2026-11-18T12:00:00+00:00",
        GIT_COMMITTER_DATE="2026-11-18T12:00:00+00:00",
    )
    return env


def make_repo(tmp_path: Path, files: Mapping[str, str | bytes]) -> tuple[Path, dict[str, str]]:
    repo = tmp_path / "repo"
    env = git_env(tmp_path)
    for rel, content in files.items():
        path = repo / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        if isinstance(content, bytes):
            path.write_bytes(content)
        else:
            path.write_text(content, encoding="utf-8")
    for args in (["init", "-q", "-b", "main"], ["add", "-A"], ["commit", "-q", "-m", "synthetic"]):
        subprocess.run(["git", "-C", str(repo), *args], env=env, check=True, capture_output=True)
    return repo, env


def run_generator(repo: Path, out: Path, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--repo", str(repo), "--ref", "HEAD", "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def front(page: Path) -> dict[str, object]:
    text = page.read_text(encoding="utf-8")
    data = yaml.safe_load(text[4 : text.index("\n---", 4)])
    assert isinstance(data, dict)
    return data


def relations(out: Path) -> dict[Relation, str]:
    """Every typed relation the generator wrote, with its ``because`` reason."""
    found: dict[Relation, str] = {}
    for sub in ("sources", "entities", "concepts"):
        for page in sorted((out / sub).glob("*.md")):
            for rel in front(page).get("relations") or []:  # type: ignore[attr-defined]
                key = (page.stem, rel["type"], rel["target"], rel["confidence"])
                found[key] = rel["because"]
    return found


SPEC = "docs/specs/2026-11-18-lean-rewrite-design.md"
SYNTHETIC = {
    SPEC: (
        "# Design\n\nThe engine package `mailroom_engine` is planned.\n\n"
        "| Req | What | Where |\n|:---|:---|:---|\n"
        "| R1 | Score every run | Dojo, engine |\n"
        "| R2 | Keep the record | Record |\n"
        "| R3 | Keep history | Audit record-keeping; docs/x/record.md |\n"
        "| R4 | Domain-free | Tests; `record` fixtures |\n"
        "| R8 | Tests detect failure | All; see `docs/x-record.md` |\n"
    ),
    "packages/record/pyproject.toml": (
        '[project]\nname = "mailroom-record"\ndescription = "The run record."\n'
    ),
    "packages/record/src/mailroom_record/__init__.py": 'OLD = "config/scoring-old/x.yaml"\n',
    "packages/dojo/pyproject.toml": (
        '[project]\nname = "mailroom-dojo"\ndescription = "Scores runs."\n'
        'dependencies = ["mailroom-record>=0.1"]\n'
    ),
    "packages/dojo/src/mailroom_dojo/score.py": (
        'import mailroom_record\n\nCONFIG = "config/scoring/default.yaml"\n'
    ),
    "packages/dojo/README.md": "# mailroom_dojo\n\nScores runs.\n",
    "config/scoring/default.yaml": "threshold: 1\n",
    "docs/adr/0001-keep-a-record.md": (
        "# ADR 0001: keep a record\n\nServes R2. The `mailroom_record` package holds every run.\n"
    ),
    "docs/test-strategy-dojo.md": (
        "# Test strategy: `mailroom_dojo`\n\nWhat the Dojo must prove.\n\n"
        "## Principles\n\n- Tests build runs with `mailroom_record`.\n\n"
        "## Traceability\n\n| R8 | the fault tests |\n"
    ),
    "docs/adr/0002-retire-the-old-tree.md": (
        "# ADR 0002: retire the old tree\n\nRemoves `packages/record-old` from the tree.\n"
    ),
    "docs/plans/2026-11-18-dojo-plan.md": (
        "# Dojo plan\n\nServes R1 to R3 (see `R8-checklist.md`; R4 indirectly, through the record).\n"
    ),
    "docs/budget.md": "# Budget\n\n## Reserves\n\n| R1 | cash |\n",
    "docs/notes.md": f"# Notes from {MACHINE_PATH}\n\nThe engine will run it. See `docs/x-record.md`.\n",
    "docs/links.md": f"# Thread {PROJECT_LINK}\n\nPlain text.\n",
    "docs/naïve.md": "# Naïve notes\n\nPlain text.\n",
}

EXPECTED: set[Relation] = {
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r1", "extracted"),
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r2", "extracted"),
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r3", "extracted"),
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r4", "extracted"),
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r8", "extracted"),
    ("req-r1", "involves", "pkg-dojo", "extracted"),
    ("req-r1", "involves", "planned-engine", "extracted"),
    ("req-r2", "involves", "pkg-record", "extracted"),
    ("pkg-dojo", "depends-on", "pkg-record", "extracted"),
    ("pkg-dojo", "references", "cfg-scoring", "extracted"),
    ("src-packages-dojo-readme", "documents", "pkg-dojo", "extracted"),
    ("src-adr-0001-keep-a-record", "serves", "req-r2", "extracted"),
    ("src-adr-0001-keep-a-record", "documents", "pkg-record", "extracted"),
    ("src-test-strategy-dojo", "documents", "pkg-dojo", "extracted"),
    ("src-test-strategy-dojo", "documents", "pkg-record", "inferred"),
    ("src-test-strategy-dojo", "serves", "req-r8", "extracted"),
    ("src-plans-2026-11-18-dojo-plan", "serves", "req-r1", "extracted"),
    ("src-plans-2026-11-18-dojo-plan", "serves", "req-r2", "extracted"),
    ("src-plans-2026-11-18-dojo-plan", "serves", "req-r3", "extracted"),
    ("src-plans-2026-11-18-dojo-plan", "serves", "req-r4", "inferred"),
    ("src-notes", "mentions", "planned-engine", "inferred"),
}


@pytest.fixture(scope="module")
def built(tmp_path_factory: pytest.TempPathFactory) -> tuple[subprocess.CompletedProcess[str], Path]:
    tmp = tmp_path_factory.mktemp("synthetic")
    repo, env = make_repo(tmp, SYNTHETIC)
    out = tmp / "knowledge"
    return run_generator(repo, out, env), out


def test_typed_relations_are_exactly_the_evidenced_ones(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    result, out = built
    assert result.returncode == 0, result.stdout + result.stderr
    assert set(relations(out)) == EXPECTED


@pytest.mark.parametrize(
    "req",
    [
        "req-r3",  # "record-keeping" and an unbackticked docs/x/record.md: words and paths
        "req-r4",  # a backticked bare `record`: code, not prose
        "req-r8",  # a backticked file name `docs/x-record.md`
    ],
)
def test_a_name_in_a_where_cell_counts_only_as_a_bare_word(
    built: tuple[subprocess.CompletedProcess[str], Path], req: str
) -> None:
    _, out = built
    assert not [k for k in relations(out) if k[0] == req and k[1] == "involves"]


def test_a_longer_package_path_does_not_name_the_package(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    assert not [k for k in relations(out) if k[0] == "src-adr-0002-retire-the-old-tree"]


def test_mentions_are_inferred_and_say_why(built: tuple[subprocess.CompletedProcess[str], Path]) -> None:
    _, out = built
    mentions = {k: v for k, v in relations(out).items() if k[1] == "mentions"}
    assert mentions == {
        ("src-notes", "mentions", "planned-engine", "inferred"): (
            "phrase 'the engine' appears 1 time(s); no import name"
        )
    }


def test_only_a_serves_line_or_table_gives_a_serves_edge(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    serves = {(k[0], k[2]) for k in relations(out) if k[1] == "serves"}
    plan = "src-plans-2026-11-18-dojo-plan"
    # "R1 to R3" is expanded; R8 inside a backticked file name and the "Reserves" table are not claims
    assert serves == {
        ("src-adr-0001-keep-a-record", "req-r2"),
        ("src-test-strategy-dojo", "req-r8"),
        (plan, "req-r1"),
        (plan, "req-r2"),
        (plan, "req-r3"),
        (plan, "req-r4"),
    }


def test_a_requirement_the_serves_line_calls_indirect_is_inferred(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    because = relations(out)[("src-plans-2026-11-18-dojo-plan", "serves", "req-r4", "inferred")]
    assert "indirect" in because


def test_extracted_evidence_wins_over_inferred_for_one_pair() -> None:
    gen = load_generator()
    w = gen.Wiki()
    for slug in ("a", "b", "c"):
        w.new_page(slug, slug, "concept", "2026-11-18", "2026-11-18", origin=slug)
    w.rel("a", "b", "serves", "heuristic", conf="inferred")
    w.rel("a", "b", "serves", "table row")
    w.rel("a", "c", "serves", "table row")
    w.rel("a", "c", "serves", "heuristic", conf="inferred")
    assert w.pages["a"]["rels"][("b", "serves")] == {"confidence": "extracted", "because": ["table row"]}
    assert w.pages["a"]["rels"][("c", "serves")] == {"confidence": "extracted", "because": ["table row"]}


def test_imports_and_dependencies_give_depends_on(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    because = relations(out)[("pkg-dojo", "depends-on", "pkg-record", "extracted")]
    assert "pyproject dependency 'mailroom-record>=0.1'" in because
    assert "imports mailroom_record in mailroom_dojo/score.py" in because


def test_quoted_machine_paths_and_links_are_replaced(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    result, out = built
    assert result.returncode == 0, result.stdout + result.stderr
    notes = (out / "sources" / "src-notes.md").read_text(encoding="utf-8")
    links = (out / "sources" / "src-links.md").read_text(encoding="utf-8")
    assert MACHINE_PATH not in notes and "<abs-path>" in notes
    assert DOT_AI not in links and "<link removed>" in links


def test_non_ascii_file_names_are_kept(built: tuple[subprocess.CompletedProcess[str], Path]) -> None:
    _, out = built
    page = out / "sources" / "src-na-ve.md"
    assert page.exists()
    assert front(page)["repo_path"] == "docs/naïve.md"


def test_clean_replaces_machine_paths_and_links() -> None:
    gen = load_generator()
    text = gen.clean(f"see {MACHINE_PATH}/x and {PROJECT_LINK} and Claude-" + "Session: abc")
    assert MACHINE_PATH not in text and DOT_AI not in text and "Session:" not in text
    assert text.count("<abs-path>") == 1 and "<link removed>" in text
    # the whole token carrying the link goes, not just the host: no tail of the URL is left
    assert "0123abcd" not in text and "/project/" not in text and "https:" not in text


def test_clean_strips_relative_markdown_links_to_their_text() -> None:
    """Regression (#33's ADR and plan headers): a relative link copied into a wiki page breaks."""
    gen = load_generator()
    text = gen.clean("**Design:** [the master design](../specs/x.md) and [ADR-0011](0011-y.md#a).")
    assert text == "**Design:** the master design and ADR-0011."
    assert gen.clean("[site](https://example.org/a) [anchor](#here)") == (
        "[site](https://example.org/a) [anchor](#here)"
    )


def test_unsafe_output_exits_2_names_the_page_and_writes_nothing(tmp_path: Path) -> None:
    # A file path is never rewritten, so a session link in a path reaches the safety scan.
    repo, env = make_repo(tmp_path, {"docs/" + DOT_AI + "/code/x.md": "# X\n\nPlain.\n"})
    out = tmp_path / "knowledge"
    kept = out / "sources" / "src-kept.md"
    kept.parent.mkdir(parents=True)
    kept.write_text("kept\n", encoding="utf-8")

    result = run_generator(repo, out, env)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "sources/src-claude-ai-code-x.md" in result.stdout + result.stderr
    assert DOT_AI not in result.stdout + result.stderr
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "sources/src-kept.md"
    ]


def test_a_machine_path_in_a_file_name_exits_2_and_writes_nothing(tmp_path: Path) -> None:
    # A file name is never rewritten by clean(): the path reaches repo_path and the body as is.
    repo, env = make_repo(tmp_path, {"docs/notes " + MACHINE_PATH + "/x.md": "# X\n\nPlain.\n"})
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 2, result.stdout + result.stderr
    assert "sources/src-notes-home-alice-work-x.md" in result.stdout + result.stderr
    assert MACHINE_PATH not in result.stdout + result.stderr
    assert not out.exists()


def test_readme_and_docs_readme_get_distinct_slugs(tmp_path: Path) -> None:
    files = {"README.md": "# Root\n\nRoot.\n", "docs/README.md": "# Docs\n\nDocs.\n", "docs/x.md": "# X\n"}
    repo, env = make_repo(tmp_path, files)
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 0, result.stdout + result.stderr
    pages = {p.stem: front(p)["repo_path"] for p in (out / "sources").glob("*.md")}
    # only the colliding pair changes: README.md keeps src-readme, docs/x.md keeps src-x
    assert pages == {"src-readme": "README.md", "src-docs-readme": "docs/README.md", "src-x": "docs/x.md"}


@pytest.mark.parametrize(
    ("files", "message"),
    [
        (
            {"a-b.md": "# A\n", "a/b.md": "# B\n"},
            "error: a/b.md and a-b.md both make the page slug src-a-b; rename one; nothing written",
        ),
        (
            {"docs/glossary.md": "# Glossary\n\n## Run record\n\nA.\n\n## Run-record\n\nB.\n"},
            "error: glossary heading 'Run-record' and glossary heading 'Run record' both make the "
            "page slug term-run-record; rename one; nothing written",
        ),
        (
            {"config/a_b/x.yaml": "x: 1\n", "config/a-b/y.yaml": "y: 1\n"},
            "error: config area config/a_b and config area config/a-b both make the page slug "
            "cfg-a-b; rename one; nothing written",
        ),
    ],
    ids=["sources", "glossary", "config"],
)
def test_a_duplicate_slug_is_a_one_line_input_error(
    tmp_path: Path, files: dict[str, str], message: str
) -> None:
    repo, env = make_repo(tmp_path, files)
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 1, result.stdout + result.stderr
    assert result.stderr.strip().splitlines() == [message]
    assert not out.exists()


def test_a_malformed_pyproject_is_a_one_line_input_error(tmp_path: Path) -> None:
    repo, env = make_repo(
        tmp_path, {"packages/x/pyproject.toml": "[project\n", "packages/x/src/mailroom_x/a.py": ""}
    )
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith("error: packages/x/pyproject.toml at HEAD is not valid TOML (")
    assert lines[0].endswith("); nothing written")
    assert not out.exists()


def test_bad_yaml_in_a_synthesis_page_is_a_one_line_input_error(tmp_path: Path) -> None:
    repo, env = make_repo(tmp_path, {"docs/x.md": "# X\n"})
    out = tmp_path / "knowledge"
    page = out / "synthesis" / "syn-bad.md"
    page.parent.mkdir(parents=True)
    page.write_text("---\ntitle: [unclosed\n---\n\n# Bad\n", encoding="utf-8")

    result = run_generator(repo, out, env)

    assert result.returncode == 1, result.stdout + result.stderr
    lines = result.stderr.strip().splitlines()
    assert len(lines) == 1, result.stderr
    assert lines[0].startswith("error: synthesis/syn-bad.md frontmatter is not valid YAML (")
    assert lines[0].endswith("); nothing written")
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "synthesis/syn-bad.md"
    ]


def test_invalid_utf8_exits_1_with_one_line_naming_the_file(tmp_path: Path) -> None:
    repo, env = make_repo(tmp_path, {"docs/bad.md": b"# Bad \xff\n"})
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 1, result.stdout + result.stderr
    assert "Traceback" not in result.stderr
    assert result.stderr.strip().splitlines() == [
        "error: docs/bad.md at HEAD is not valid UTF-8; nothing written"
    ]
    assert not out.exists()


FENCE = "`" * 3


def test_a_heading_or_row_inside_a_code_fence_is_not_a_serves_table(tmp_path: Path) -> None:
    spec = "# Design\n\n| Req | What | Where |\n|:---|:---|:---|\n| R5 | Five | Dojo |\n| R6 | Six | Dojo |\n"
    doc = (
        "# Fence plan\n\nPlain text.\n\n"
        "## Traceability\n\n"
        f"{FENCE}bash\n# a shell comment, not a heading\n{FENCE}\n\n"
        "| R5 | the real row |\n\n"
        "## Example\n\n"
        f"{FENCE}text\n## Serves\n| R6 | an example row |\n{FENCE}\n"
    )
    repo, env = make_repo(tmp_path, {SPEC: spec, "docs/plans/2026-11-18-fence-plan.md": doc})
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 0, result.stdout + result.stderr
    serves = {k[2] for k in relations(out) if k[0] == "src-plans-2026-11-18-fence-plan" and k[1] == "serves"}
    assert serves == {"req-r5"}


def test_a_nested_config_area_owns_its_own_paths(tmp_path: Path) -> None:
    files = {
        "config/clients/defaults.yaml": "a: 1\n",
        "config/clients/acme/profile.yaml": "b: 2\n",
        "packages/dojo/pyproject.toml": '[project]\nname = "mailroom-dojo"\n',
        "packages/dojo/src/mailroom_dojo/load.py": 'PROFILE = "config/clients/acme/profile.yaml"\n',
        "docs/guide.md": "# Guide\n\nSee [the profile](../config/clients/acme/profile.yaml).\n",
    }
    repo, env = make_repo(tmp_path, files)
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 0, result.stdout + result.stderr
    refs = {k[2] for k in relations(out) if k[0] == "pkg-dojo" and k[1] == "references"}
    assert refs == {"cfg-clients-acme"}
    guide = (out / "sources" / "src-guide.md").read_text(encoding="utf-8")
    assert "[[cfg-clients-acme]]" in guide
    assert "[[cfg-clients]]" not in guide


def test_a_mailto_link_is_not_an_unresolved_relative_link(tmp_path: Path) -> None:
    doc = "# Contact\n\nWrite to [the team](mailto:team@example.invalid).\n"
    repo, env = make_repo(tmp_path, {"docs/contact.md": doc})
    out = tmp_path / "knowledge"

    result = run_generator(repo, out, env)

    assert result.returncode == 0, result.stdout + result.stderr
    assert "docs with unresolved relative links: none" in result.stdout


def test_a_requirement_id_inside_a_file_name_is_not_a_requirement_link(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    plan = (out / "sources" / "src-plans-2026-11-18-dojo-plan.md").read_text(encoding="utf-8")
    assert "[[req-r1]]" in plan  # the positive control: a requirement the prose names
    assert "[[req-r8]]" not in plan  # only inside `R8-checklist.md`
