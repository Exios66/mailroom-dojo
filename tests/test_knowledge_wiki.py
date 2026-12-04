"""The knowledge wiki: its generator is deterministic and the committed wiki has no broken link.

There is deliberately no test that the committed wiki matches the current docs: a docs change
would turn it red. Staleness is handled by ``knowledge/_meta/log.md`` and ``make wiki``.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parent.parent
GENERATOR = ROOT / "tools" / "wiki" / "build_wiki.py"
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:[|#][^\]]*)?\]\]")


def run_generator(out: Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(GENERATOR), "--repo", str(ROOT), "--ref", "HEAD", "--out", str(out)],
        capture_output=True,
        text=True,
        check=False,
    )


def snapshot(folder: Path) -> dict[str, bytes]:
    return {str(p.relative_to(folder)): p.read_bytes() for p in sorted(folder.rglob("*")) if p.is_file()}


def wiki_pages(wiki: Path) -> list[Path]:
    """Every Markdown page, the generated graph exports excepted (they are build output)."""
    return [p for p in sorted(wiki.rglob("*.md")) if p.parent.name != "graph"]


def broken_links(wiki: Path) -> list[str]:
    """Each wikilink or relation target that names no page, as ``file -> target``."""
    pages = wiki_pages(wiki)
    slugs = {p.stem for p in pages}
    problems: list[str] = []
    for page in pages:
        text = page.read_text(encoding="utf-8")
        targets = [m.group(1).strip() for m in WIKILINK.finditer(text)]
        if text.startswith("---\n"):
            front = yaml.safe_load(text[4 : text.index("\n---", 4)]) or {}
            targets += [str(r.get("target", "")) for r in front.get("relations") or []]
        problems += [f"{page.relative_to(wiki)} -> {t}" for t in targets if t not in slugs]
    return problems


def test_generator_is_deterministic(tmp_path: Path) -> None:
    first, second = tmp_path / "first", tmp_path / "second"
    for out in (first, second):
        result = run_generator(out)
        assert result.returncode == 0, result.stdout + result.stderr
    a, b = snapshot(first), snapshot(second)
    assert len([k for k in a if k.startswith("sources/")]) > 10  # it wrote real pages
    assert a.keys() == b.keys()
    assert [k for k in a if a[k] != b[k]] == []


def test_generator_keeps_hand_written_files_and_rewrites_its_own(tmp_path: Path) -> None:
    out = tmp_path / "knowledge"
    kept = {
        "synthesis/demo-overview.md": "---\ntitle: Demo\nsummary: A demo synthesis page.\n---\n\nBody.\n",
        "_meta/log.md": "# Log\n\n## [2026-01-01] ingest | demo\n",
        "_meta/SCHEMA.md": "# Schema\n",
        "_meta/graph/graph.json": "{}\n",
    }
    for rel, text in kept.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(text, encoding="utf-8")
    stale = out / "sources" / "src-no-longer-exists.md"
    stale.parent.mkdir(parents=True)
    stale.write_text("stale\n", encoding="utf-8")

    result = run_generator(out)

    assert result.returncode == 0, result.stdout + result.stderr
    for rel, text in kept.items():
        assert (out / rel).read_text(encoding="utf-8") == text, rel
    assert not stale.exists()
    index = (out / "_meta" / "index.md").read_text(encoding="utf-8")
    assert "- [[demo-overview]]: A demo synthesis page." in index


def test_committed_wiki_has_no_broken_links() -> None:
    wiki = ROOT / "knowledge"
    assert len(wiki_pages(wiki)) > 100
    assert broken_links(wiki) == []


def test_link_check_reports_a_broken_link(tmp_path: Path) -> None:
    (tmp_path / "concepts").mkdir()
    (tmp_path / "concepts" / "a.md").write_text(
        "---\ntitle: A\nrelations:\n- target: missing-rel\n---\n\nSee [[b|B]] and [[ghost]].\n",
        encoding="utf-8",
    )
    (tmp_path / "concepts" / "b.md").write_text(
        "---\ntitle: B\n---\n\nBack to [[a#top]].\n", encoding="utf-8"
    )

    assert broken_links(tmp_path) == ["concepts/a.md -> ghost", "concepts/a.md -> missing-rel"]
