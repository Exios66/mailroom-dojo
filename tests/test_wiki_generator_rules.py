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
        "## Principles\n\n- Tests build runs with `mailroom_record`.\n"
    ),
    "docs/notes.md": f"# Notes from {MACHINE_PATH}\n\nThe engine will run it. See `docs/x-record.md`.\n",
    "docs/links.md": f"# Thread {PROJECT_LINK}\n\nPlain text.\n",
    "docs/naïve.md": "# Naïve notes\n\nPlain text.\n",
}

EXPECTED: set[Relation] = {
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r1", "extracted"),
    ("src-specs-2026-11-18-lean-rewrite-design", "defines", "req-r2", "extracted"),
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


def test_a_backticked_file_name_in_a_where_cell_is_not_a_package(
    built: tuple[subprocess.CompletedProcess[str], Path],
) -> None:
    _, out = built
    assert not [k for k in relations(out) if k[0] == "req-r8" and k[1] == "involves"]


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
    assert serves == {("src-adr-0001-keep-a-record", "req-r2")}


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
