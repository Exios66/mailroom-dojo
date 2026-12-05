"""Label review: which revisions exist, how two differ, and how to make a new one from a base.

- ``catalog(paths)``: every named label set (``label-sets.yaml``) with its snapshots, and every
  committed snapshot under ``labels/`` with its kind, manifest hash, builder, date (from its id;
  a Hub snapshot is pinned by revision instead), file and row counts and the sets that name it:
  the list a revision picker chooses from.
- ``diff_revisions(a, b)``: per class and field, how many counted cells were added, removed,
  changed in value, changed only in tier or presence, or left unchanged between two loaded
  revisions; documents only one of them counts, and documents whose class or subclass changed.
  A document only one revision holds has its cells counted as removed (only in ``a``) or added
  (only in ``b``). A document that changed class has its old class's cells counted as removed
  under that class and its new class's cells as added under the new one. Counts only, never a value.
- ``plan_label_set(paths, base=..., name=..., replace=..., add=..., remove=...)``: a new named
  set built from a base set by swapping, adding or removing member snapshots. Nothing is
  written: the plan carries the new member list, the text that would be appended to
  ``label-sets.yaml`` and the problems found (an existing name, a snapshot with no committed
  directory, two snapshots of a layer a set holds once). Load the planned members with
  ``load_revision(plan["snapshots"])`` to check them strictly and diff them against the base.
- ``write_label_set(paths, plan)``: append a clean plan's entry to ``label-sets.yaml``, only
  when the file is byte-identical to what was planned against (checked again just before the
  replace) and the result still reads back with the new set in it; refuses otherwise and
  writes nothing. The file keeps its permission bits. It never touches a snapshot.
- ``revision_commands(paths, snapshot_id)``: the repository commands that verify, rebuild or
  derive a snapshot of that kind, with placeholders for sources outside the repository. A
  command naming the committed snapshot as its output is the ``--check`` form (compare only);
  a command that writes names a new snapshot id. A snapshot derived from another
  (``source.derived_from``) is offered no importer command, only its re-derivation. A
  committed snapshot is never edited in place: a new revision is a new snapshot id
  (``labels/README.md``).
"""

from __future__ import annotations

import json
import os
import stat
import tempfile
from collections.abc import Mapping, Sequence
from hashlib import sha256
from pathlib import Path
from typing import Any

from mailroom_labels.eda.data import ClientPaths, EdaData, _manifest, snapshot_date
from mailroom_labels.errors import ConfigError
from mailroom_labels.models import SNAPSHOT_ID_PATTERN
from mailroom_record.hashing import canonical_json

__all__ = ["catalog", "diff_revisions", "plan_label_set", "revision_commands", "write_label_set"]


def catalog(paths: ClientPaths) -> dict[str, Any]:
    """The label sets and committed snapshots (see the module docstring), sorted by name."""
    from mailroom_labels.labelset import load_label_set_names

    sets = load_label_set_names(paths.label_sets)
    snapshots = []
    for directory in sorted(d for d in paths.labels.iterdir() if d.is_dir()):
        manifest = _manifest(directory)
        if manifest is None:
            continue
        files = manifest.get("files") or []
        raw_source = manifest.get("source")
        source: dict[str, Any] = raw_source if isinstance(raw_source, dict) else {}
        pin = source.get("revision") or source.get("commit")
        snapshots.append(
            {
                "snapshot_id": directory.name,
                "kind": manifest.get("kind"),
                "manifest_hash": manifest.get("manifest_hash"),
                "builder": manifest.get("builder"),
                "date": snapshot_date(directory.name),
                "source_pin": str(pin)[:12] if pin else None,
                "files": len(files),
                "rows": sum(int(f.get("rows", 0)) for f in files if isinstance(f, dict)),
                "known_warnings": len(manifest.get("known_warnings") or []),
                "in_sets": [name for name, ids in sets.items() if directory.name in ids],
            }
        )
    return {
        "label_sets": [{"name": name, "snapshots": list(ids)} for name, ids in sets.items()],
        "snapshots": snapshots,
    }


def _cell_key(cell: Any) -> tuple[str, str, str]:
    return cell.presence, cell.tier, canonical_json(cell.value).decode("utf-8")


def diff_revisions(a: EdaData, b: EdaData) -> dict[str, Any]:
    """How revision ``b`` differs from ``a`` (see the module docstring). Both must count the
    same sets."""
    if a.sets != b.sets:
        raise ValueError(f"the revisions count different sets: {list(a.sets)} and {list(b.sets)}")
    rows_a = {r.document_id: r for r in a.rows}
    rows_b = {r.document_id: r for r in b.rows}
    classes: dict[str, dict[str, dict[str, int]]] = {}
    kinds = ("added", "removed", "value_changed", "tier_or_presence_changed", "unchanged")

    def counts(cls: str, name: str) -> dict[str, int]:
        return classes.setdefault(cls, {}).setdefault(name, dict.fromkeys(kinds, 0))

    # A document only one revision holds: its cells are removed or added, like a class change.
    for doc_id in sorted(set(rows_a) - set(rows_b)):
        for name in rows_a[doc_id].cells:
            counts(rows_a[doc_id].doc_class, name)["removed"] += 1
    for doc_id in sorted(set(rows_b) - set(rows_a)):
        for name in rows_b[doc_id].cells:
            counts(rows_b[doc_id].doc_class, name)["added"] += 1
    for doc_id in sorted(set(rows_a) & set(rows_b)):
        ra, rb = rows_a[doc_id], rows_b[doc_id]
        if ra.doc_class != rb.doc_class:
            # A field of another class is another field: the old class's cells are removed and
            # the new class's added, each under its own class.
            for name in ra.cells:
                counts(ra.doc_class, name)["removed"] += 1
            for name in rb.cells:
                counts(rb.doc_class, name)["added"] += 1
            continue
        for name in sorted(set(ra.cells) | set(rb.cells)):
            row = counts(ra.doc_class, name)
            ca, cb = ra.cells.get(name), rb.cells.get(name)
            if ca is None:
                row["added"] += 1
            elif cb is None:
                row["removed"] += 1
            else:
                ka, kb = _cell_key(ca), _cell_key(cb)
                if ka[2] != kb[2]:
                    row["value_changed"] += 1
                elif ka != kb:
                    row["tier_or_presence_changed"] += 1
                else:
                    row["unchanged"] += 1
    both = set(rows_a) & set(rows_b)
    class_changed = sum(rows_a[d].doc_class != rows_b[d].doc_class for d in both)
    subclass_changed = sum(rows_a[d].subclass != rows_b[d].subclass for d in both)
    return {
        "documents": {
            "only_in_a": len(set(rows_a) - set(rows_b)),
            "only_in_b": len(set(rows_b) - set(rows_a)),
            "in_both": len(both),
            "class_changed": class_changed,
            "subclass_changed": subclass_changed,
        },
        "classes": {cls: dict(sorted(f.items())) for cls, f in sorted(classes.items())},
    }


def _entry_text(name: str, description: str, snapshots: Sequence[str]) -> str:
    lines = [f"  {json.dumps(name)}:", f"    description: {json.dumps(description)}", "    snapshots:"]
    lines += [f"      - {s}" for s in snapshots]
    return "\n".join(lines) + "\n"


def plan_label_set(
    paths: ClientPaths,
    *,
    base: str,
    name: str,
    description: str,
    replace: Mapping[str, str] | None = None,
    add: Sequence[str] = (),
    remove: Sequence[str] = (),
) -> dict[str, Any]:
    """A new label set from a base set (see the module docstring). Never writes."""
    import re

    from mailroom_labels.labelset import SINGLE_SNAPSHOT_KINDS, load_label_set_names

    text = paths.label_sets.read_bytes()
    sets = load_label_set_names(paths.label_sets)
    problems: list[str] = []
    if base not in sets:
        raise ConfigError(paths.label_sets, [f"no base set named {base!r}"])
    if name in sets:
        problems.append(f"a set named {name!r} exists")
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
        problems.append(f"{name!r} is not a set name (letters, digits, '.', '_' and '-')")
    members = list(sets[base])
    changes = []
    for old, new in (replace or {}).items():
        if old not in members:
            problems.append(f"{old} is not a member of {base}")
            continue
        members[members.index(old)] = new
        changes.append(f"replace {old} with {new}")
    for sid in remove:
        if sid not in members:
            problems.append(f"{sid} is not a member of {base}")
            continue
        members.remove(sid)
        changes.append(f"remove {sid}")
    for sid in add:
        members.append(sid)
        changes.append(f"add {sid}")
    kinds: dict[str, list[str]] = {}
    for sid in members:
        if not re.fullmatch(SNAPSHOT_ID_PATTERN, sid):
            problems.append(f"{sid!r} is not a snapshot id")
            continue
        manifest = _manifest(paths.labels / sid)
        if manifest is None:
            problems.append(f"{sid}: no committed snapshot under labels/")
            continue
        kinds.setdefault(str(manifest.get("kind")), []).append(sid)
    for kind in SINGLE_SNAPSHOT_KINDS:
        if len(kinds.get(kind, [])) > 1:
            problems.append(f"two {kind} snapshots ({', '.join(kinds[kind])}); a set holds one")
    if len(set(members)) != len(members):
        problems.append("a snapshot is named twice")
    if not members:
        problems.append("the set has no snapshots")
    return {
        "base": base,
        "name": name,
        "snapshots": members,
        "changes": changes,
        "entry_text": _entry_text(name, description, members),
        "label_sets_sha256": sha256(text).hexdigest(),
        "problems": problems,
    }


def write_label_set(paths: ClientPaths, plan: Mapping[str, Any]) -> Path:
    """Append a clean plan's entry to ``label-sets.yaml`` (see the module docstring). Raises
    ``ConfigError`` and writes nothing when the plan has problems, the file changed since it
    was planned (checked when reading it and again just before the replace), or the result does
    not read back with the new set. The new file keeps the old one's permission bits, and no
    partial file is left behind on any failure. (Only an edit in the instant between the last
    check and the replace can still be lost; nothing here locks the file.)"""
    from mailroom_labels import labelset

    path = paths.label_sets
    if plan["problems"]:
        raise ConfigError(path, ["the plan has problems", *plan["problems"]])
    changed = ConfigError(path, ["the file changed since the plan was made; plan again"])
    data = path.read_bytes()
    if sha256(data).hexdigest() != plan["label_sets_sha256"]:
        raise changed
    mode = stat.S_IMODE(path.stat().st_mode)
    text = data.decode("utf-8")
    new = text + ("" if text.endswith("\n") else "\n") + plan["entry_text"]
    fd, tmp = tempfile.mkstemp(prefix=".label-sets.", suffix=".partial", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(new)
        os.chmod(tmp, mode)
        got = labelset.load_label_set_names(tmp)
        if list(got.get(plan["name"], ())) != list(plan["snapshots"]):
            raise ConfigError(path, ["the appended entry does not read back as planned"])
        if sha256(path.read_bytes()).hexdigest() != plan["label_sets_sha256"]:
            raise changed
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)
    return path


_IMPORTERS = {
    "hub": "import-hub",
    "interim": "import-interim",
    "near_gold": "import-near-gold",
    "review": "import-review",
    "subclass_correction": "import-subclass-corrections",
}


def revision_commands(
    paths: ClientPaths, snapshot_id: str, *, new_id: str = "<new-snapshot-id>"
) -> list[dict[str, str]]:
    """The commands that check, rebuild or derive a snapshot like ``snapshot_id`` (see the
    module docstring): ``{purpose, command, runs_offline}``. Paths are relative to the
    workspace root; ``<...>`` marks a value the person supplies."""
    manifest = _manifest(paths.labels / snapshot_id)
    if manifest is None:
        raise ConfigError(None, [f"no committed snapshot {snapshot_id!r} under labels/"])
    kind = str(manifest.get("kind"))
    profile = paths.profile.relative_to(paths.root).as_posix()
    labels = paths.labels.relative_to(paths.root).as_posix()
    out = [
        {
            "purpose": "verify the committed snapshot strictly (read only)",
            "command": f"mailroom-labels verify --strict --profile {profile} {labels}/{snapshot_id}"
            + ("" if kind == "hub" else f" {labels}/<hub snapshot>"),
            "runs_offline": "yes",
        }
    ]
    raw_source = manifest.get("source")
    derived = raw_source.get("derived_from") if isinstance(raw_source, dict) else None
    is_derived = isinstance(derived, dict) and bool(derived.get("snapshot_id"))
    # A derived snapshot was not imported: its importer's --check could never match (importers
    # write no derived_from) and a re-import would undo the derivation, so only the
    # re-derivation below is offered.
    importer = None if is_derived else _IMPORTERS.get(kind)
    if importer is not None:
        out.append(
            {
                "purpose": f"rebuild it from its source and compare, writing nothing ({kind} importer; "
                "arguments: packages/labels/README.md, 'Importers')",
                "command": (
                    f"mailroom-labels {importer} --out {labels}/{snapshot_id} <source arguments> --check"
                ),
                "runs_offline": "needs the source files at the pinned commit or revision",
            }
        )
        out.append(
            {
                "purpose": "import a new revision of the same source under a new snapshot id (writes a new "
                "folder; never replaces the committed one)",
                "command": f"mailroom-labels {importer} --out {labels}/{new_id} <source arguments>",
                "runs_offline": "needs the source files",
            }
        )
    if kind == "review":
        script = "python packages/labels/scripts/derive_review_snapshot.py"
        warnings = f"{paths.client.relative_to(paths.root).as_posix()}/known-warnings.yaml"
        if is_derived and isinstance(derived, dict):
            # A derivation cannot be derived from again (the script refuses): compare it with a
            # fresh derivation from its own source, which is not kept under labels/.
            out.append(
                {
                    "purpose": "derive it again from its source snapshot and compare, writing nothing "
                    "(how to extract the source: the script's docstring)",
                    "command": f"{script} --source <scratch>/labels/{derived['snapshot_id']} "
                    f"--out {labels}/{snapshot_id} --known-warnings {warnings} --check",
                    "runs_offline": "yes, from the source snapshot extracted to <scratch>",
                }
            )
        else:
            out.append(
                {
                    "purpose": "derive a new review snapshot from this one, notes naming the reviewing "
                    "role (writes a new folder; never replaces this one)",
                    "command": f"{script} --source {labels}/{snapshot_id} --out {labels}/{new_id} "
                    f"--known-warnings {warnings}",
                    "runs_offline": "yes",
                }
            )
    return out
