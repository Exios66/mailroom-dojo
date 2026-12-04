"""Value-centred evidence excerpts with a pointer to the full span (owner rulings of
2026-12-03 on the near-gold re-import).

An evidence excerpt longer than the cap is replaced by a **concise excerpt**: a window of the
full excerpt, at most ``max_chars`` characters with its ellipsis markers, chosen so that it still
shows the label's value where the full excerpt showed it. The concise excerpt is the evidence of
record; the full span is reference only and never overrides it. Nothing in ``resolve``, the
quality gate or the reports reads the pointer.

Choosing the window (``window_excerpt``):

- The value's text is found in the full excerpt as the sandbox's anchoring check finds a quote
  (``mailroom_sandbox.gold_labels.locate`` at the pinned commit): whitespace runs collapse to
  one space, first exactly, then case-insensitively; offsets map back to the full excerpt.
- A scalar value: the window is centred on its first occurrence. A list value: each element's
  first occurrence is found, and the window covers as many found elements as fit (the earliest
  such run), centred on them.
- The window ends are moved inward to word boundaries when that keeps the value inside, and a
  cut end carries the marker (``…`` before a window that does not start the excerpt, after one
  that does not end it).
- A value found nowhere in the full excerpt (or no value) keeps the head cut
  (``shorten_excerpt``): its status was not caused by shortening.
- A value found but longer than any window can hold: the window starts at the value and the row
  is flagged ``value_exceeds_cap``.

Every shortened excerpt carries ``full_span`` (``full_span_pointer``): where the full excerpt
comes from (repository, commit, repository-relative file, document id and line, field,
evidence index),
its sha256 and length, the window's ``start`` and ``end`` in it, and the value status. It holds
no text. ``check_full_spans`` re-derives each concise excerpt from its pointer.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from hashlib import sha256
from pathlib import Path
from typing import Any

__all__ = [
    "VALUE_STATUSES",
    "Window",
    "check_full_spans",
    "concise_text",
    "full_span_pointer",
    "locate",
    "shorten_excerpt",
    "value_texts",
    "window_excerpt",
]

#: How a concise excerpt holds the label's value: every found value inside the window; only
#: some list elements inside; the value not found in the full excerpt either (or no value);
#: the value longer than the cap.
VALUE_STATUSES = ("inside", "partial", "not_found", "no_value", "exceeds_cap")

_SPACE = re.compile(r"\s")
_WS = re.compile(r"\s+")


def shorten_excerpt(text: str, max_chars: int, marker: str) -> str:
    """``text`` unchanged when it has at most ``max_chars`` characters; else its longest
    prefix that ends before a whitespace character (or, with none, its plain prefix), trimmed,
    plus ``marker``, at most ``max_chars`` characters in all. Characters are code points, so a
    multi-byte character is never split."""
    if len(text) <= max_chars:
        return text
    room = max_chars - len(marker)
    head = text[:room]
    if not _SPACE.match(text[room]):  # the cut falls inside a word: back up to its start
        spaces = [m.start() for m in _SPACE.finditer(head)]
        if spaces and head[: spaces[-1]].strip():
            head = head[: spaces[-1]]
    return head.rstrip() + marker


def _collapse(text: str) -> tuple[str, list[int]]:
    """Text with whitespace runs collapsed to one space, and each kept character's offset."""
    out: list[str] = []
    idx: list[int] = []
    prev_space = False
    for i, ch in enumerate(text):
        if ch.isspace():
            if prev_space:
                continue
            out.append(" ")
            prev_space = True
        else:
            out.append(ch)
            prev_space = False
        idx.append(i)
    return "".join(out), idx


def locate(needle: str, text: str) -> tuple[int, int] | None:
    """The first span of ``needle`` in ``text`` (whitespace-, then case-insensitive), as
    ``(start, end)`` offsets in ``text``; ``None`` when it is not there."""
    q = _WS.sub(" ", needle).strip()
    if not q:
        return None
    collapsed, idx = _collapse(text)
    pos = collapsed.find(q)
    if pos >= 0:
        return idx[pos], idx[pos + len(q) - 1] + 1
    folded: list[str] = []
    back: list[int] = []
    for i, ch in enumerate(collapsed):
        piece = ch.casefold()
        folded.append(piece)
        back.extend([i] * len(piece))
    hay, want = "".join(folded), q.casefold()
    pos = hay.find(want)
    if pos >= 0 and want:
        return idx[back[pos]], idx[back[pos + len(want) - 1]] + 1
    return None


def value_texts(value: Any) -> tuple[list[str], bool]:
    """The texts to find for a label value, and whether it is a list: a string is itself, a
    number its decimal form, a list its elements' texts; anything else has none."""
    if isinstance(value, list):
        return [t for x in value for t in value_texts(x)[0]], True
    if isinstance(value, str):
        return ([value] if value.strip() else []), False
    if isinstance(value, int | float) and not isinstance(value, bool):
        return [str(value)], False
    return [], False


@dataclass(frozen=True)
class Window:
    """A concise excerpt: ``text`` (with markers) shows ``full[start:end]``; ``status`` is one
    of ``VALUE_STATUSES``; the counts are of the value's texts (list elements)."""

    text: str
    start: int
    end: int
    status: str
    values_total: int
    values_found: int
    values_in_window: int


def concise_text(full: str, start: int, end: int, marker: str) -> str:
    """``full[start:end]`` with ``marker`` before it when it does not start ``full`` and after
    it when it does not end ``full``: how a pointer's offsets reproduce the concise excerpt."""
    return (marker if start > 0 else "") + full[start:end] + (marker if end < len(full) else "")


def _best_run(spans: list[tuple[int, int]], room: int) -> tuple[int, int] | None:
    """The earliest run of found spans (by start) holding the most spans within ``room``."""
    ordered = sorted(spans)
    best: tuple[int, int, int] | None = None  # (count, start, end)
    for i, (a, _) in enumerate(ordered):
        end = a
        count = 0
        for _, stop in ordered[i:]:
            if max(end, stop) - a > room:
                break
            end, count = max(end, stop), count + 1
        if count and (best is None or count > best[0]):
            best = (count, a, end)
    return None if best is None else (best[1], best[2])


def _place(n: int, a: int, b: int, cap: int, m: int) -> tuple[int, int] | None:
    """A window ``[s, e)`` of a text of length ``n > cap`` holding ``[a, b)`` with its markers
    within ``cap``, centred on ``[a, b)``; ``None`` when no window holds it."""
    one, both = cap - m, cap - m - m  # room with one marker (at an end) or two (in the middle)
    s = a - (both - (b - a)) // 2  # the centred two-marker window's start
    if b <= one and (s <= 0 or b - a > both):
        return 0, one
    if a >= n - one and (s + both >= n or b - a > both):
        return n - one, n
    if b - a > both:
        return None
    return s, s + both


def _to_words(full: str, s: int, e: int, a: int, b: int) -> tuple[int, int]:
    """Move cut ends inward to word boundaries and past edge whitespace, never past
    ``[a, b)``."""
    n = len(full)
    if 0 < s < a and not full[s - 1].isspace() and not full[s].isspace():
        nxt = _SPACE.search(full, s, a)
        if nxt is not None:
            s = nxt.start() + 1
    while 0 < s < a and full[s].isspace():
        s += 1
    if b < e < n and not full[e - 1].isspace() and not full[e].isspace():
        cuts = [m.start() for m in _SPACE.finditer(full, b, e)]
        if cuts:
            e = cuts[-1]
    while b < e < n and full[e - 1].isspace():
        e -= 1
    return s, e


def window_excerpt(full: str, value: Any, max_chars: int, marker: str) -> Window:
    """The concise excerpt of ``full`` for a label ``value`` (module docstring); ``full``
    unchanged (status ``inside`` or the value status) when it fits ``max_chars``."""
    texts, _ = value_texts(value)
    found = [span for t in texts if (span := locate(t, full)) is not None]
    total, n, m = len(texts), len(full), len(marker)
    if n <= max_chars:
        status = "no_value" if not texts else "not_found" if not found else "inside"
        return Window(full, 0, n, status, total, len(found), len(found))
    if not found:
        head = shorten_excerpt(full, max_chars, marker)
        return Window(head, 0, len(head) - m, "no_value" if not texts else "not_found", total, 0, 0)
    run, placed = None, None
    for room in (max_chars - m - m, max_chars - m):  # inside the excerpt, then at one end
        run = _best_run(found, room)
        placed = None if run is None else _place(n, run[0], run[1], max_chars, m)
        if placed is not None:
            break
    if run is None or placed is None:
        a = min(found)[0]
        e = min(a + max_chars - m - (m if a > 0 else 0), n)
        if e < n:
            spaces = [x.start() for x in _SPACE.finditer(full, a + 1, e)]
            e = spaces[-1] if spaces else e
        text = concise_text(full, a, e, marker)
        inside = sum(1 for x, y in found if a <= x and y <= e)
        return Window(text, a, e, "exceeds_cap", total, len(found), inside)
    s, e = _to_words(full, placed[0], placed[1], run[0], run[1])
    inside = sum(1 for x, y in found if s <= x and y <= e)
    status = "inside" if inside == len(found) else "partial"
    return Window(concise_text(full, s, e, marker), s, e, status, total, len(found), inside)


def full_span_pointer(
    *,
    repository: str,
    commit: str,
    path: str,
    doc_id: str,
    line: int,
    field: str,
    evidence_index: int,
    full: str,
    window: Window,
    is_list: bool,
) -> dict[str, Any]:
    """The ``full_span`` reference a shortened excerpt carries: no text, only where the full
    excerpt is, its sha256 and length, the window's offsets in it and the value status."""
    pointer: dict[str, Any] = {
        "repository": repository,
        "commit": commit,
        "path": path,
        "doc_id": doc_id,
        "line": line,
        "field": field,
        "evidence_index": evidence_index,
        "sha256": sha256(full.encode("utf-8")).hexdigest(),
        "chars": len(full),
        "start": window.start,
        "end": window.end,
        "value": window.status,
    }
    if is_list:
        pointer["values"] = {
            "total": window.values_total,
            "found": window.values_found,
            "in_window": window.values_in_window,
        }
    return pointer


def check_full_spans(snapshot_dir: Path | str, source_root: Path | str) -> dict[str, Any]:
    """Re-derive every concise excerpt of an overlay snapshot from its ``full_span`` pointer,
    reading the full excerpts from ``source_root`` (a checkout of the pointer's repository at
    its commit). Each source file must have the sha256 the snapshot manifest recorded (so the
    checkout is at the pinned content); each pointer's line must hold its document, whose
    evidence item hashes to the pointer's sha256 and length; the window offsets with the markers
    must reproduce the concise text, and re-choosing the window must give the same text and value
    status. Returns counts and a list of problems (document, field and kind only, no text); an
    excerpt over the cap without a pointer is a problem too."""
    from mailroom_labels.snapshot import load_snapshot

    snapshot_dir, source_root = Path(snapshot_dir), Path(source_root)
    snap = load_snapshot(snapshot_dir)
    source = snap.manifest.source
    policy = source.get("excerpts")
    if not isinstance(policy, Mapping):
        return {"pointers": 0, "agree": 0, "problems": [{"kind": "no_excerpt_policy"}]}
    marker, cap = policy["marker"], policy["max_chars"]
    pinned = {f["path"]: f["sha256"] for f in source["files"]}
    sources: dict[str, dict[int, Any] | None] = {}
    problems: list[dict[str, Any]] = []
    pointers = agree = 0

    def source_rows(path: str) -> dict[int, Any] | None:
        if path not in sources:
            file = source_root / path
            data = file.read_bytes() if path in pinned and file.is_file() else None
            if data is None or sha256(data).hexdigest() != pinned[path]:
                sources[path] = None  # each pointer into it is reported
            else:
                rows = {}
                for number, raw in enumerate(data.split(b"\n"), start=1):  # as the importer numbers lines
                    if raw.strip():
                        try:
                            rows[number] = json.loads(raw)
                        except ValueError:
                            rows[number] = None
                sources[path] = rows
        return sources[path]

    for file in sorted(snapshot_dir.glob("*.jsonl")):
        for raw in file.read_text(encoding="utf-8").splitlines():
            row = json.loads(raw)
            for field, label in (row.get("labels") or {}).items():
                for index, span in enumerate(label.get("evidence") or []):
                    if not isinstance(span, dict):
                        continue
                    where = {"doc": row.get("doc_id"), "field": field, "evidence_index": index}
                    pointer = span.get("full_span")
                    if pointer is None:
                        if isinstance(span.get("text"), str) and len(span["text"]) > cap:
                            problems.append({**where, "kind": "over_cap_without_pointer"})
                        continue
                    pointers += 1
                    kind = _check_pointer(pointer, span, label, row, source_rows, marker, cap)
                    if kind is None:
                        agree += 1
                    else:
                        problems.append({**where, "kind": kind})
    return {"pointers": pointers, "agree": agree, "problems": problems}


def _check_pointer(
    pointer: Mapping[str, Any],
    span: Mapping[str, Any],
    label: Mapping[str, Any],
    row: Mapping[str, Any],
    source_rows: Any,
    marker: str,
    cap: int,
) -> str | None:
    """``None`` when the pointer reproduces the concise excerpt, else what disagrees."""
    if pointer.get("doc_id") != row.get("doc_id"):
        return "pointer_names_another_document"
    rows = source_rows(pointer["path"])
    if rows is None:
        return "source_file_not_pinned"
    src = rows.get(pointer["line"])
    if not isinstance(src, dict) or src.get("doc_id") != pointer["doc_id"]:
        return "line_holds_another_document"
    try:
        full = src["labels"][pointer["field"]]["evidence"][pointer["evidence_index"]]["text"]
    except (KeyError, IndexError, TypeError):
        return "no_such_evidence_item"
    if not isinstance(full, str) or sha256(full.encode("utf-8")).hexdigest() != pointer["sha256"]:
        return "sha256_differs"
    if len(full) != pointer["chars"]:
        return "length_differs"
    concise = concise_text(full, pointer["start"], pointer["end"], marker)
    if concise != span["text"] or len(concise) > cap:
        return "offsets_do_not_reproduce_text"
    again = window_excerpt(full, label.get("value"), cap, marker)
    if (again.text, again.start, again.end, again.status) != (
        span["text"],
        pointer["start"],
        pointer["end"],
        pointer["value"],
    ):
        return "window_not_rederived"
    if (again.status == "exceeds_cap") != bool(span.get("value_exceeds_cap")):
        return "exceeds_cap_flag_differs"
    return None
