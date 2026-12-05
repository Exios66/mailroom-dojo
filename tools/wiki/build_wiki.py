#!/usr/bin/env python3
"""Generate the knowledge wiki's source, entity and concept pages from a git ref.

Reads the repository's committed state only (``git ls-tree`` and ``git show`` on ``--ref``),
never the working tree, and writes pages under ``--out`` (default ``knowledge/``). The raw
sources stay untouched: this script only reads them.

Every edge comes from evidence in the committed files:

- wikilinks: markdown links and backticked repo paths that resolve, ``ADR-000N``, ``R<N>``
  references, package import names or ``packages/<name>`` paths, glossary see-also and
  Source lines;
- relations: ``depends-on`` (pyproject dependencies, imports in ``packages/*/src``),
  ``serves`` ("Serves ..." lines and requirement tables), ``documents``, ``defines``,
  ``involves``, ``references``, ``part-of`` (all ``extracted``), except three heuristics
  marked ``inferred``: ``mentions`` (a phrase-only match), ``documents`` where a plan,
  ADR, hand-off or test strategy names the package in its first lines but not in its title
  or first paragraph, and ``serves`` for a requirement a "Serves" line names only in a
  parenthetical that calls it indirect. A name inside a file name or path is never
  evidence. For one pair, extracted evidence replaces an inferred guess.

What it rewrites on every run: ``sources/``, ``entities/``, ``concepts/`` and
``_meta/index.md``. What it never touches: ``synthesis/``, ``_meta/log.md``,
``_meta/SCHEMA.md`` and ``_meta/graph/``. The index lists the synthesis pages it finds.

Quoted prose, titles and reasons pass through ``clean()`` (machine paths and session links
replaced). Every page is rendered in memory first and scanned with the repository's own
session-link pattern (``.claude/hooks/no_session_links.py``) and a machine-path pattern;
anything those still find (a file path is never rewritten) stops the run before a file is
written.

Usage: python tools/wiki/build_wiki.py [--repo PATH] [--ref origin/main] [--out DIR]
Exit status: 0 written; 1 an input could not be read (bad ref, a file that is not UTF-8, a
``pyproject.toml`` that is not TOML, synthesis frontmatter that is not YAML, two inputs
making one slug), nothing written; 2 the safety scan found a session link or a machine path
in the output, nothing written.
"""

from __future__ import annotations

import argparse
import ast
import importlib.util
import posixpath
import re
import shutil
import subprocess
import sys
import tomllib
from collections import defaultdict
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[2]
GENERATED_DIRS = ("sources", "entities", "concepts")
# Never read as sources: the wiki itself (no self-ingestion) and third-party vendored files.
EXCLUDED_PREFIXES = ("knowledge/", "tools/wiki/vendor/")
PLANNED = {
    # slug: (import name, packages dir, phrase regex, title)
    "planned-engine": (
        "mailroom_engine",
        "engine",
        r"\bthe engine\b",
        "mailroom_engine (the engine, planned)",
    ),
    "planned-launcher": (
        "mailroom_launcher",
        "launcher",
        r"\bthe launcher\b",
        "mailroom_launcher (the launcher, planned)",
    ),
}


def _session_link_pattern() -> re.Pattern[str]:
    """The PreToolUse hook's pattern (kept in step with the CI guard by the governance tests).

    Reused rather than copied, so the wiki refuses exactly what the repository's guards
    refuse: any claude.ai link, a session id or trailer, and the tool footer.
    """
    path = REPO_ROOT / ".claude" / "hooks" / "no_session_links.py"
    spec = importlib.util.spec_from_file_location("_wiki_no_session_links", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    pattern: re.Pattern[str] = module.PATTERN
    return pattern


SESSION_LINK_RE = _session_link_pattern()
ABS_PATH_RE = re.compile(r"(?<![\w.])/(?:mnt|home|root|tmp|Users|private|var|opt|srv)/[^\s`)'\"]*")
LINK_RE = re.compile(r"(?<!!)\[[^\]]*\]\(([^)\s]+)\)")
TICK_RE = re.compile(r"`([^`\s]+)`")
ADR_RE = re.compile(r"\bADR-?0*([0-9]{1,4})\b")
REQ_RE = re.compile(r"\bR(10|[1-9])\b")
RANGE_RE = re.compile(r"\bR(10|[1-9])\s*(?:to|-|–)\s*R(10|[1-9])\b")
FOLDER = {"source": "sources", "entity": "entities", "concept": "concepts"}


class WikiInputError(Exception):
    """An input the generator cannot use: a bad ref, unreadable text, TOML or YAML, a slug clash."""


def git(repo: Path, *args: str, what: str = "") -> str:
    """Run git and decode its output as UTF-8; any failure is a one-line ``WikiInputError``."""
    cmd = ["git", "-C", str(repo), "-c", "core.quotePath=false", *args]
    result = subprocess.run(cmd, check=False, capture_output=True)
    if result.returncode != 0:
        msg = result.stderr.decode("utf-8", "replace").strip().splitlines()
        raise WikiInputError(f"git {args[0]} failed: {msg[0] if msg else result.returncode}")
    try:
        return result.stdout.decode("utf-8")
    except UnicodeDecodeError:
        raise WikiInputError(f"{what or 'git ' + args[0] + ' output'} is not valid UTF-8") from None


def pkg_named(text: str, imp: str, pdir: str) -> bool:
    """The package is named by its import name or its ``packages/<dir>`` path (not a longer one)."""
    return bool(re.search(rf"\b{imp}\b", text) or re.search(rf"\bpackages/{pdir}(?![\w-])", text))


def req_numbers(seg: str) -> set[str]:
    """The requirement numbers ``R<N>`` names in ``seg``, with a range such as ``R1 to R10`` expanded."""
    rs = set(REQ_RE.findall(seg))
    for a1, a2 in RANGE_RE.findall(seg):
        rs.update(str(i) for i in range(int(a1), int(a2) + 1))
    return rs


def bare_word(word: str, text: str) -> bool:
    """``word`` stands alone in ``text``: not part of a file name, path or hyphenated word."""
    return bool(re.search(rf"(?<![\w./-]){re.escape(word)}(?![\w/-]|\.\w)", text, re.I))


def strip_paths(text: str) -> str:
    """``text`` without backticked spans and path-like tokens, so a file name is not prose."""
    text = re.sub(r"`[^`]*`", " ", text)
    return re.sub(r"\S*/\S*|\S+\.(?:md|py|toml|ya?ml|json|txt)\b", " ", text)


def file_list(files: set[str] | list[str]) -> str:
    """Up to three file names, then ``(+N more files)``."""
    fl = sorted(files)
    return ", ".join(fl[:3]) + (f" (+{len(fl) - 3} more files)" if len(fl) > 3 else "")


def slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")


def gh_anchor(heading: str) -> str:
    return re.sub(r"[^\w\- ]", "", heading.strip().lower()).replace(" ", "-")


RELATIVE_LINK_RE = re.compile(r"\[([^\]\n]+)\]\((?![a-zA-Z][a-zA-Z0-9+.-]*:|#)[^)\s]+\)")


def clean(text: str) -> str:
    """Make quoted repo prose safe for a page: no wikilink syntax, no machine paths, no links.

    A whitespace-delimited token that carries a session link is replaced whole (so no tail of
    the URL is left), then any remaining match (a footer spanning words) is replaced.
    """
    text = text.replace("[[", "[ [").replace("]]", "] ]")
    # A relative Markdown link points from the quoted doc's folder, so it breaks on a wiki page:
    # keep its text. Links with a scheme and in-page anchors are left as they are.
    text = RELATIVE_LINK_RE.sub(r"\1", text)
    text = ABS_PATH_RE.sub("<abs-path>", text)
    text = re.sub(
        r"\S+", lambda m: "<link removed>" if SESSION_LINK_RE.search(m.group()) else m.group(), text
    )
    return SESSION_LINK_RE.sub("<link removed>", text)


def one_line(text: str, limit: int = 160) -> str:
    """The first sentence of ``text``, cut to ``limit`` characters, for the index."""
    text = re.sub(r"\s+", " ", text).strip()
    match = re.match(r"(.+?[.!?])(?:\s|$)", text)
    sentence = match.group(1) if match else text
    return shorten(sentence, limit)


def shorten(text: str, limit: int) -> str:
    """``text`` cut at a word boundary to at most ``limit`` characters, marked with ``...``."""
    if len(text) <= limit:
        return text
    return text[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:") + "..."


def paragraphs(md: str) -> list[str]:
    """The prose paragraphs of ``md``: no code blocks, comments, headings, quotes or tables."""
    paras: list[str] = []
    cur: list[str] = []
    in_code = in_comment = False
    for line in md.splitlines():
        s = line.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code:
            continue
        if s.startswith("<!--") or in_comment:
            in_comment = "-->" not in s
            continue
        if not s or s.startswith(("#", ">", "|")):
            if cur:
                paras.append(" ".join(cur))
                cur = []
            continue
        cur.append(s)
    if cur:
        paras.append(" ".join(cur))
    return paras


def first_paragraph(md: str) -> str:
    for p in paragraphs(md):
        if SESSION_LINK_RE.search(p):
            continue
        return shorten(p, 500)
    return ""


def status_line(md: str) -> str:
    """The value of a ``Status:`` line near the top, ignoring table rows and headings."""
    for line in md.splitlines()[:25]:
        if line.lstrip().startswith(("|", "#")):
            continue
        match = re.search(r"\*{0,2}Status\*{0,2}:\*{0,2}\s*([^.\n]+)", line)
        if match:
            value = match.group(1).strip().strip("*").strip()
            if value:
                return value
    return ""


def title_of(md: str, path: str) -> str:
    for line in md.splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    return path


def source_slug(path: str, full: bool = False) -> str:
    """``src-`` plus the path without ``.md`` (and without ``docs/`` unless ``full``)."""
    p = path[:-3] if path.endswith(".md") else path
    if p.startswith("docs/") and not full:
        p = p[5:]
    return "src-" + slugify(p)


def source_slugs(paths: list[str]) -> dict[str, str]:
    """A slug per document: the short slug, or the full-path slug where two short slugs coincide.

    ``README.md`` and ``docs/README.md`` both shorten to ``src-readme``; the second becomes
    ``src-docs-readme`` and every other page keeps its slug. A collision even the full paths
    cannot resolve (``a-b.md`` and ``a/b.md``) is left for ``Wiki.new_page`` to refuse.
    """
    short: dict[str, list[str]] = defaultdict(list)
    for p in paths:
        short[source_slug(p)].append(p)
    return {p: source_slug(p, full=len(short[source_slug(p)]) > 1) for p in paths}


def dump_page(fm: dict[str, Any], body: str) -> str:
    front = yaml.safe_dump(fm, sort_keys=False, allow_unicode=True, width=10000)
    return f"---\n{front}---\n\n{body.rstrip()}\n"


def read_frontmatter(path: Path, name: str) -> dict[str, Any]:
    """The YAML frontmatter of ``path``; unreadable text or YAML is a ``WikiInputError`` on ``name``."""
    try:
        text = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        raise WikiInputError(f"{name} is not valid UTF-8") from None
    if not text.startswith("---\n"):
        return {}
    end = text.find("\n---", 4)
    if end < 0:
        return {}
    try:
        data = yaml.safe_load(text[4:end])
    except yaml.YAMLError as exc:
        first = str(exc).strip().splitlines()[0] if str(exc).strip() else type(exc).__name__
        raise WikiInputError(f"{name} frontmatter is not valid YAML ({first})") from None
    return data if isinstance(data, dict) else {}


class Wiki:
    """The pages being built: frontmatter, wikilinks with reasons, typed relations, body."""

    def __init__(self) -> None:
        self.pages: dict[str, dict[str, Any]] = {}
        self.origin: dict[str, str] = {}

    def new_page(
        self, slug: str, title: str, ptype: str, created: str, updated: str, origin: str, **extra: Any
    ) -> None:
        """Add a page; ``origin`` names what made it, for the error when two inputs share a slug."""
        if slug in self.pages:
            raise WikiInputError(
                f"{clean(origin)} and {clean(self.origin[slug])} both make the page slug {slug}; rename one"
            )
        self.origin[slug] = origin
        fm: dict[str, Any] = {
            "title": clean(title),
            "type": ptype,
            "created": created,
            "updated": updated,
            "status": "draft",
            "author": "llm",
            "generated": True,
        }
        fm.update(extra)
        self.pages[slug] = {"fm": fm, "links": defaultdict(set), "rels": {}, "body": [], "summary": ""}

    def link(self, src: str, tgt: str, reason: str) -> None:
        if tgt in self.pages and tgt != src:
            self.pages[src]["links"][tgt].add(reason)

    def rel(self, src: str, tgt: str, rtype: str, because: str, conf: str = "extracted") -> None:
        if tgt not in self.pages or tgt == src:
            return
        because = clean(because)
        rels = self.pages[src]["rels"]
        existing = rels.get((tgt, rtype))
        if not existing or (existing["confidence"] == "inferred" and conf == "extracted"):
            # extracted evidence wins: the pair is no longer a guess, and keeps only real reasons
            rels[(tgt, rtype)] = {"confidence": conf, "because": [because]}
        elif existing["confidence"] == conf and because not in existing["because"]:
            existing["because"].append(because)


def build(repo: Path, ref: str, out: Path) -> dict[str, Any]:  # noqa: C901 - one linear pass
    sha = git(repo, "rev-parse", "--short", ref).strip()
    # -z: every file name raw (no C-quoting), so non-ASCII names are kept, not dropped
    listing = git(repo, "ls-tree", "-r", "-z", "--name-only", ref, what=f"a file name on {ref}")
    tree = sorted(f for f in listing.split("\0") if f and not f.startswith(EXCLUDED_PREFIXES))
    tree_set = set(tree)
    dirs: set[str] = set()
    for f in tree:
        parts = f.split("/")
        for i in range(1, len(parts)):
            dirs.add("/".join(parts[:i]))

    def show(p: str) -> str:
        return git(repo, "show", f"{ref}:{p}", what=f"{p} at {ref}")

    # per-file first and last commit dates on the ref (one git call)
    dates: dict[str, list[str]] = defaultdict(list)
    cur = ""
    for line in git(repo, "log", "--format=@%cs", "--name-only", ref, what=f"git log of {ref}").splitlines():
        if line.startswith("@"):
            cur = line[1:]
        elif line.strip():
            dates[line.strip()].append(cur)
    ref_date = git(repo, "log", "-1", "--format=%cs", ref).strip()

    def created(p: str) -> str:
        return min(dates[p]) if dates.get(p) else ref_date

    def updated(p: str) -> str:
        return max(dates[p]) if dates.get(p) else ref_date

    w = Wiki()
    pages = w.pages

    # ---------------- nodes ---------------------------------------------------
    docs = [f for f in tree if f.endswith(".md")]
    doc_text = {d: show(d) for d in docs}
    path_to_slug = source_slugs(docs)
    for d in docs:
        s = path_to_slug[d]
        w.new_page(
            s,
            title_of(doc_text[d], d),
            "source",
            created(d),
            updated(d),
            d,
            tags=["repo-doc", d.split("/")[0].lstrip(".") or "root"],
            bibkey=f"mailroomdojo-{created(d)[:4]}-{s[4:]}",
            repo_path=d,
        )

    pkg_dirs = sorted({f.split("/")[1] for f in tree if f.startswith("packages/") and f.count("/") >= 2})
    pkg_info: dict[str, dict[str, Any]] = {}
    for p in pkg_dirs:
        pp = f"packages/{p}/pyproject.toml"
        if pp not in tree_set:
            continue
        try:
            proj = tomllib.loads(show(pp)).get("project", {})
        except tomllib.TOMLDecodeError as exc:
            raise WikiInputError(f"{pp} at {ref} is not valid TOML ({exc})") from None
        s = f"pkg-{p}"
        pkg_info[p] = {"slug": s, "imp": "mailroom_" + p, "dist": proj.get("name", ""), "data": proj}
        w.new_page(
            s,
            f"mailroom_{p} (packages/{p})",
            "entity",
            created(pp),
            updated(pp),
            f"package packages/{p}",
            tags=["package", "built"],
            repo_path=f"packages/{p}",
            lifecycle="built",
        )
        pages[s]["summary"] = proj.get("description", "") or f"The {p} package."
    dist_to_pkg = {v["dist"]: k for k, v in pkg_info.items()}
    imp_to_pkg = {v["imp"]: k for k, v in pkg_info.items()}

    all_doc_text = "\n".join(doc_text.values())
    for s, (imp, pdir, _, title) in PLANNED.items():
        if pdir not in pkg_info and re.search(rf"\b{imp}\b", all_doc_text):
            w.new_page(
                s,
                title,
                "entity",
                ref_date,
                ref_date,
                f"planned package {imp}",
                tags=["package", "planned"],
                lifecycle="planned",
            )
            pages[s]["summary"] = f"Planned package `{imp}`; named in the docs, not built yet."

    # config areas and label snapshots
    area_files: dict[str, list[str]] = defaultdict(list)
    for f in tree:
        parts = f.split("/")
        if parts[0] == "config" and len(parts) >= 3:
            area = "/".join(parts[:3]) if parts[1] == "clients" and len(parts) >= 4 else "/".join(parts[:2])
            area_files[area].append(f)
        elif parts[0] == "labels" and len(parts) >= 3:
            area_files["/".join(parts[:2])].append(f)
    area_slug: dict[str, str] = {}
    for area, files in sorted(area_files.items()):
        s = ("cfg-" if area.startswith("config/") else "labels-") + slugify(area.split("/", 1)[1])
        area_slug[area] = s
        kind = "config-area" if area.startswith("config/") else "label-snapshot"
        w.new_page(
            s,
            area,
            "entity",
            min(created(f) for f in files),
            max(updated(f) for f in files),
            f"{kind.replace('-', ' ')} {area}",
            tags=[kind],
            repo_path=area,
            lifecycle="built",
        )
        pages[s]["summary"] = f"{'Configuration area' if kind == 'config-area' else 'Label snapshot'} " + (
            f"`{area}/` ({len(files)} files)."
        )
        pages[s]["body"].append(
            f"Repository path: `{area}/` at `{sha}`.\n\nFiles ({len(files)}):\n"
            + "\n".join(f"- `{f}`" for f in files[:40])
            + ("\n- ..." if len(files) > 40 else "")
        )

    # requirements R1..R10 from the spec table
    spec = "docs/specs/2026-11-18-lean-rewrite-design.md"
    spec_slug = path_to_slug.get(spec, "")
    req_where: dict[str, tuple[str, str]] = {}
    if spec in doc_text:
        for line in doc_text[spec].splitlines():
            m = re.match(r"\|\s*R(10|[1-9])\s*\|\s*(.+?)\s*\|\s*(.+?)\s*\|\s*$", line)
            if m and f"R{m.group(1)}" not in req_where:
                req_where[f"R{m.group(1)}"] = (m.group(2), m.group(3))
        heads: dict[str, str] = {}
        for line in doc_text[spec].splitlines():
            m = re.match(r"###\s+(R[0-9].*)", line)
            if m:
                for r in re.findall(r"R(10|[1-9])\b", m.group(1).split(".")[0]):
                    heads.setdefault(f"R{r}", m.group(1).strip())
        for r in sorted(req_where, key=lambda x: int(x[1:])):
            summ, where = req_where[r]
            s = f"req-{r.lower()}"
            w.new_page(
                s,
                f"{r}: {clean(summ)}",
                "concept",
                created(spec),
                updated(spec),
                f"requirement {r}",
                tags=["requirement"],
                sources=[f"[[{spec_slug}]]"],
            )
            pages[s]["summary"] = f"Requirement {r}: {one_line(clean(summ))}"
            pages[s]["body"].append(
                f"Requirement {r} of the master design (`{spec}`), requirements table.\n\n"
                f"**Requirement:** {clean(summ)}\n\n**Where (as the table states):** {clean(where)}"
                + (f"\n\n**Spec section:** {clean(heads[r])}" if r in heads else "")
            )
            w.rel(spec_slug, s, "defines", "requirements table row in the design spec")
            # Package names count only as words in the cell, never inside a file name or path.
            words = strip_paths(where)
            for p in pkg_info:
                if bare_word(p, words):
                    w.rel(s, pkg_info[p]["slug"], "involves", f"spec table: {r} lists '{where}'")
            for ps, (_, pdir, _, _) in PLANNED.items():
                if bare_word(pdir, words):
                    w.rel(s, ps, "involves", f"spec table: {r} lists '{where}'")
    req_slugs = {r: f"req-{r.lower()}" for r in req_where}

    # glossary terms
    gl = "docs/glossary.md"
    if gl in doc_text:
        term_anchor: dict[str, str] = {}
        parsed: list[tuple[str, str, str]] = []
        for sec in re.split(r"^## ", doc_text[gl], flags=re.M)[1:]:
            head, _, rest = sec.partition("\n")
            s = "term-" + slugify(head)
            term_anchor[gh_anchor(head)] = s
            parsed.append((head.strip(), s, rest))
        for head, s, _ in parsed:
            w.new_page(
                s,
                head,
                "concept",
                created(gl),
                updated(gl),
                f"glossary heading '{head}'",
                tags=["glossary-term"],
                sources=[f"[[{path_to_slug[gl]}]]"],
            )
            w.rel(path_to_slug[gl], s, "defines", "term heading in docs/glossary.md")
        for _, s, rest in parsed:
            definition = clean(first_paragraph(rest))
            pages[s]["summary"] = one_line(definition) or "Glossary term."
            pages[s]["body"].append(f"Glossary term from `{gl}`.\n\n{definition}")
            for anchor in re.findall(r"\]\(#([^)]+)\)", rest):
                if anchor in term_anchor:
                    w.link(s, term_anchor[anchor], "glossary see-also")
            m = re.search(r"^Source:\s*(.+)$", rest, re.M)
            if m:
                src_line = m.group(1)
                pages[s]["body"].append(f"Source line: {clean(src_line)}")
                for tok in re.findall(r"[\w./-]+\.md", src_line):
                    if tok in path_to_slug:
                        w.link(s, path_to_slug[tok], "glossary Source line")
                for r in REQ_RE.findall(src_line):
                    if f"R{r}" in req_slugs:
                        w.link(s, req_slugs[f"R{r}"], "glossary Source line names requirement")

    # review-desk plan tasks D0..D7
    dp = "docs/plans/2026-11-18-review-desk-plan.md"
    if dp in doc_text and "desk" in pkg_info:
        for line in doc_text[dp].splitlines():
            m = re.match(r"\|\s*(D[0-9])\s*\|\s*(.+?)\s*\|\s*([^|]+?)\s*\|\s*$", line)
            if not m:
                continue
            tid, desc, st = m.groups()
            s = f"task-desk-{tid.lower()}"
            short = shorten(desc, 70)
            w.new_page(
                s,
                f"Desk {tid}: {clean(short)}",
                "concept",
                created(dp),
                updated(dp),
                f"desk task {tid}",
                tags=["plan-task", "desk"],
                sources=[f"[[{path_to_slug[dp]}]]"],
            )
            pages[s]["summary"] = f"Review-desk task {tid} ({one_line(clean(st), 60)})."
            pages[s]["body"].append(
                f"Task {tid} of `{dp}` (Tasks table).\n\n"
                f"**Scope:** {clean(desc)}\n\n**Status in the plan:** {clean(st)}"
            )
            w.rel(path_to_slug[dp], s, "defines", "row in the plan's Tasks table")
            w.rel(
                s,
                pkg_info["desk"]["slug"],
                "part-of",
                "task of the review-desk plan, whose package is packages/desk",
            )

    # ---------------- doc edges -------------------------------------------------
    def area_of(path: str) -> str | None:
        # the longest area wins: config/clients/<name> owns its paths, not config/clients
        best = None
        for area, s in area_slug.items():
            if (path == area or path.startswith(area + "/")) and (best is None or len(area) > len(best[0])):
                best = (area, s)
        return best[1] if best else None

    def owner_of_path(path: str) -> str | None:
        if path in path_to_slug:
            return path_to_slug[path]
        parts = path.split("/")
        if parts[0] == "packages" and len(parts) >= 2 and parts[1] in pkg_info:
            return str(pkg_info[parts[1]]["slug"])
        return area_of(path)

    def resolve(raw: str, base_dir: str) -> str | None:
        t = raw.split("#", 1)[0].split("?", 1)[0]
        t = re.sub(r":[0-9][0-9,\-]*$", "", t).rstrip("/").rstrip(".,;:")
        if not t or "://" in t or t.startswith("mailto:"):
            return None
        if t.startswith("/"):
            cands = [t.lstrip("/")]
        else:
            cands = [posixpath.normpath(posixpath.join(base_dir, t)), posixpath.normpath(t)]
        for c in cands:
            if c in tree_set or c in dirs:
                return c
        return None

    unresolved_links: dict[str, int] = defaultdict(int)
    for d in docs:
        s = path_to_slug[d]
        txt = doc_text[d]
        base = posixpath.dirname(d)
        for raw in LINK_RE.findall(txt):
            r = resolve(raw, base)
            if r:
                o = owner_of_path(r)
                if o:
                    w.link(s, o, "markdown link")
            elif "://" not in raw and not raw.startswith(("#", "mailto:")):
                unresolved_links[d] += 1
        for raw in TICK_RE.findall(txt):
            if "/" not in raw and not raw.endswith(".md"):
                continue
            r = resolve(raw, base)
            if r:
                o = owner_of_path(r)
                if o:
                    w.link(s, o, "backticked repo path")
        for n in ADR_RE.findall(txt):
            pre = f"docs/adr/{int(n):04d}-"
            for p2, s2 in path_to_slug.items():
                if p2.startswith(pre):
                    w.link(s, s2, f"mentions ADR-{int(n):04d}")
        # a requirement id inside a file name or path (`R8-checklist.md`) is not a reference
        prose = re.sub(r"`[^`\s]*[/.][^`\s]*`|\S*/\S*|\S+\.(?:md|py|toml|ya?ml|json|txt)\b", " ", txt)
        for r in req_numbers(prose):
            if f"R{r}" in req_slugs:
                w.link(s, req_slugs[f"R{r}"], "requirement reference")
        for p, info in pkg_info.items():
            if pkg_named(txt, info["imp"], p):
                w.link(s, info["slug"], "names the package")
        for ps, (imp, pdir, phrase, _) in PLANNED.items():
            if ps not in pages:
                continue
            if pkg_named(txt, imp, pdir):
                w.link(s, ps, "names the planned package")
            else:
                n_hits = len(re.findall(phrase, txt, re.I))
                if n_hits:
                    w.rel(
                        s,
                        ps,
                        "mentions",
                        f"phrase '{phrase[2:-2]}' appears {n_hits} time(s); no import name",
                        conf="inferred",
                    )
        # serves: a "Serves ..." sentence near the top
        head = "\n".join(txt.splitlines()[:15])
        m = re.search(r"\bServes\b(.+?)(?:\.\s|\.$|\n\n)", head, re.S)
        if m:
            seg = re.sub(r"`[^`]*`", " ", m.group(1))  # an R<N> inside a file name is not a claim
            # a parenthetical the line itself calls indirect ("R2 and R3 indirectly") is a
            # weaker claim than the line: its requirements are inferred, not extracted
            indirect = [x for x in re.findall(r"\(([^()]*)\)", seg) if re.search(r"indirect", x, re.I)]
            direct = req_numbers(re.sub(r"\([^()]*indirect[^()]*\)", " ", seg, flags=re.I))
            weak = set().union(*map(req_numbers, indirect)) - direct if indirect else set()
            for r in sorted(weak, key=int):  # disjoint from direct, so the order is free
                if f"R{r}" in req_slugs:
                    w.rel(
                        s,
                        req_slugs[f"R{r}"],
                        "serves",
                        "named in a parenthetical of the 'Serves ...' line that calls it indirect",
                        conf="inferred",
                    )
            for r in sorted(direct, key=int):
                if f"R{r}" in req_slugs:
                    w.rel(s, req_slugs[f"R{r}"], "serves", "'Serves ...' line at the top of the doc")
        # serves: requirement tables under a requirements-served, traceability or serves heading
        section = ""
        in_code = False
        for line in txt.splitlines():
            if line.strip().startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                continue
            hm = re.match(r"#+\s+(.*)", line)
            if hm:
                section = hm.group(1)
                continue
            if re.search(r"\b(?:requirements? served|traceability|serves)\b", section, re.I):
                tm = re.match(r"\|\s*R(10|[1-9])\b", line)
                if tm and f"R{tm.group(1)}" in req_slugs:
                    w.rel(
                        s,
                        req_slugs[f"R{tm.group(1)}"],
                        "serves",
                        f"row of the table under heading '{section.strip()}'",
                    )
        # documents: extracted when the doc lives in the package's folder or names the package
        # in its title or first paragraph; inferred when the package appears only further down
        # its first lines (it may be a dependency the doc uses, not its subject).
        parts = d.split("/")
        if parts[0] == "packages" and parts[1] in pkg_info:
            w.rel(s, pkg_info[parts[1]]["slug"], "documents", f"doc lives in packages/{parts[1]}/")
        elif (
            parts[0] == "docs" and len(parts) > 1 and parts[1] in ("adr", "plans", "handoff")
        ) or d.startswith("docs/test-strategy-"):
            paras = paragraphs(txt)
            lead = title_of(txt, "") + "\n" + (paras[0] if paras else "")
            top = "\n".join(txt.splitlines()[:12])
            named = [(info["slug"], info["imp"], p, "package") for p, info in pkg_info.items()]
            named += [
                (ps, imp, pdir, "planned package") for ps, (imp, pdir, _, _) in PLANNED.items() if ps in pages
            ]
            for slug2, imp, pdir, kind in named:
                if pkg_named(lead, imp, pdir):
                    w.rel(s, slug2, "documents", f"{kind} named in the doc's title or first paragraph")
                elif pkg_named(top, imp, pdir):
                    w.rel(
                        s,
                        slug2,
                        "documents",
                        f"{kind} named in the doc's first lines, not its title or first paragraph",
                        conf="inferred",
                    )

    # ---------------- package edges -------------------------------------------
    undeclared: list[tuple[str, str]] = []
    for p, info in pkg_info.items():
        s = info["slug"]
        proj = info["data"]
        deps = list(proj.get("dependencies", []))
        for extra, lst in sorted((proj.get("optional-dependencies") or {}).items()):
            deps += [f"{x} [extra {extra}]" for x in lst]
        declared: set[str] = set()
        for dep in deps:
            name = re.split(r"[\s<>=!~\[;]", dep, maxsplit=1)[0]
            if name in dist_to_pkg and dist_to_pkg[name] != p:
                declared.add(dist_to_pkg[name])
                w.rel(
                    s,
                    pkg_info[dist_to_pkg[name]]["slug"],
                    "depends-on",
                    f"pyproject dependency '{dep}' in packages/{p}/pyproject.toml",
                )
        imports: dict[str, set[str]] = defaultdict(set)
        cfg_refs: dict[str, set[str]] = defaultdict(set)
        for f in tree:
            if not (f.startswith(f"packages/{p}/src/") and f.endswith(".py")):
                continue
            src = show(f)
            try:
                mod = ast.parse(src)
            except SyntaxError:
                continue
            for node in ast.walk(mod):
                names: list[str] = []
                if isinstance(node, ast.Import):
                    names = [al.name for al in node.names]
                elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                    names = [node.module]
                for nm in names:
                    top_name = nm.split(".")[0]
                    if top_name in imp_to_pkg and imp_to_pkg[top_name] != p:
                        imports[imp_to_pkg[top_name]].add(f.split("/src/", 1)[1])
            # each config or label path string goes to the longest area that owns it; a longer
            # name that only starts with an area (config/x-old) is not that area's path
            for m in re.finditer(r"(?<![\w.-])(?:config|labels)/[\w./-]*", src):
                owner = area_of(m.group(0).rstrip("./"))
                if owner:
                    cfg_refs[owner].add(f.split("/src/", 1)[1])
        for q, files in sorted(imports.items()):
            w.rel(s, pkg_info[q]["slug"], "depends-on", f"imports {pkg_info[q]['imp']} in {file_list(files)}")
            if q not in declared:
                undeclared.append((p, q))
        for s2, files in sorted(cfg_refs.items()):
            w.rel(s, s2, "references", f"path string in {file_list(files)}")
        desc = proj.get("description", "")
        pages[s]["body"].append(
            f"Built package at `packages/{p}/` (`{sha}`). Distribution `{info['dist']}`, "
            f"import name `{info['imp']}`." + (f"\n\nDescription (pyproject): {clean(desc)}" if desc else "")
        )
    for ps, (imp, pdir, _, _) in PLANNED.items():
        if ps in pages:
            pages[ps]["body"].append(
                f"**status: planned.** Named in the docs as `{imp}` / `packages/{pdir}`; "
                f"no `packages/{pdir}/` exists on `{ref}` at `{sha}`."
            )

    # ---------------- source page bodies ---------------------------------------
    for d in docs:
        s = path_to_slug[d]
        txt = doc_text[d]
        st = status_line(txt)
        fp = clean(first_paragraph(txt))
        body = [f"Repository path: `{d}` (at `{sha}`)."]
        if st:
            body.append(f"Status line: {clean(st)}")
        if fp:
            body.append(f"First paragraph: {fp}")
        if unresolved_links.get(d):
            body.append(f"Relative links that resolve to no file on `{ref}`: {unresolved_links[d]}.")
        pages[s]["body"] = body + pages[s]["body"]
        pages[s]["summary"] = one_line(fp) if fp else f"Repository document `{d}`."

    # ---------------- render in memory --------------------------------------
    rendered: dict[str, str] = {}
    for slug, pg in sorted(pages.items()):
        fm = dict(pg["fm"])
        rels = [
            {"target": tgt, "type": rt, "confidence": r["confidence"], "because": "; ".join(r["because"])}
            for (tgt, rt), r in sorted(pg["rels"].items())
        ]
        if rels:
            fm["relations"] = rels
        lines = [f"# {clean(fm['title'])}", ""] + [x + "\n" for x in pg["body"]]
        if pg["links"]:
            lines.append("## Links (evidence in the repository)\n")
            for tgt in sorted(pg["links"]):
                lines.append(f"- [[{tgt}]] ({', '.join(sorted(pg['links'][tgt]))})")
        rendered[f"{FOLDER[fm['type']]}/{slug}.md"] = dump_page(fm, "\n".join(lines))
    rendered["_meta/index.md"] = render_index(out, pages, ref, sha, ref_date)

    # ---------------- safety scan, then write only if clean -------------------
    bad = sorted(
        rel for rel, text in rendered.items() if SESSION_LINK_RE.search(text) or ABS_PATH_RE.search(text)
    )
    if not bad:
        for sub in GENERATED_DIRS:
            shutil.rmtree(out / sub, ignore_errors=True)
            (out / sub).mkdir(parents=True)
        (out / "_meta").mkdir(parents=True, exist_ok=True)
        for rel, text in rendered.items():
            (out / rel).write_text(text, encoding="utf-8")
    by_type: dict[str, int] = defaultdict(int)
    rel_types: dict[str, int] = defaultdict(int)
    incoming: dict[str, int] = defaultdict(int)
    for pg in pages.values():
        by_type[pg["fm"]["type"]] += 1
        for (tgt, rt), r in pg["rels"].items():
            rel_types[f"{rt}/{r['confidence']}"] += 1
            incoming[tgt] += 1
        for tgt in pg["links"]:
            incoming[tgt] += 1
    return {
        "ref": ref,
        "sha": sha,
        "docs": len(docs),
        "pages": len(pages),
        "by_type": dict(sorted(by_type.items())),
        "wikilinks": sum(len(pg["links"]) for pg in pages.values()),
        "relations": dict(sorted(rel_types.items())),
        "undeclared_imports": undeclared,
        "unresolved_links": dict(sorted(unresolved_links.items())),
        "no_incoming": sorted(s for s in pages if not incoming[s]),
        "unsafe": bad,
    }


def render_index(out: Path, pages: dict[str, dict[str, Any]], ref: str, sha: str, ref_date: str) -> str:
    """The catalog: every page with a one-line summary, by category, synthesis pages first."""
    lines = [
        "# Wiki index",
        "",
        f"Generated by `tools/wiki/build_wiki.py` from `{ref}` at `{sha}`. Catalog only: this page is "
        "outside the graph. The conventions and workflows are in [[SCHEMA]] "
        "(`knowledge/_meta/SCHEMA.md`); the history of ingests, queries, lint passes and graph "
        "builds is in [[log]] (`knowledge/_meta/log.md`).",
        "",
        "## Synthesis (written by an agent, status draft)",
        "",
    ]
    synthesis_dir = out / "synthesis"
    synth = sorted(synthesis_dir.glob("*.md")) if synthesis_dir.is_dir() else []
    for path in synth:
        fm = read_frontmatter(path, f"synthesis/{path.name}")
        lines.append(f"- [[{path.stem}]]: {clean(str(fm.get('summary') or fm.get('title') or path.stem))}")
    if not synth:
        lines.append("- (none yet)")
    headings = (
        ("source", "Sources (one page per committed Markdown document)"),
        ("entity", "Entities (packages, config areas, label snapshots)"),
        ("concept", "Concepts (requirements, glossary terms, plan tasks)"),
    )
    for ptype, heading in headings:
        lines += ["", f"## {heading}", ""]
        lines += [
            f"- [[{slug}]]: {clean(pg['summary'])}"
            for slug, pg in sorted(pages.items())
            if pg["fm"]["type"] == ptype
        ]
    fm = {
        "title": "Wiki index",
        "type": "synthesis",
        "created": ref_date,
        "updated": ref_date,
        "status": "draft",
        "author": "llm",
        "generated": True,
    }
    return dump_page(fm, "\n".join(lines))


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    ap.add_argument("--repo", type=Path, default=REPO_ROOT, help="git repository to read (default: this one)")
    ap.add_argument("--ref", default="origin/main", help="git ref to read (default: origin/main)")
    ap.add_argument("--out", type=Path, default=REPO_ROOT / "knowledge", help="wiki folder to write")
    args = ap.parse_args(argv)
    try:
        digest = build(args.repo, args.ref, args.out)
    except WikiInputError as exc:
        print(f"error: {exc}; nothing written", file=sys.stderr)
        return 1
    print(f"ref {digest['ref']} @ {digest['sha']}; docs {digest['docs']}; pages {digest['pages']}")
    print(f"pages by type {digest['by_type']}; wikilinks {digest['wikilinks']}")
    print(f"relations {digest['relations']}")
    print(f"undeclared imports (no pyproject dependency): {digest['undeclared_imports'] or 'none'}")
    print(f"docs with unresolved relative links: {digest['unresolved_links'] or 'none'}")
    print(f"pages with no incoming edge: {digest['no_incoming'] or 'none'}")
    print(f"safety scan (session links, machine paths) offending files: {digest['unsafe'] or 'none'}")
    if digest["unsafe"]:
        print(f"error: unsafe text in {', '.join(digest['unsafe'])}; nothing written", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
