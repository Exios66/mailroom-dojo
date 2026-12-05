"""The threshold registry loader (threshold method plan, Task 1).

Guards: an owner-set number never loads without a reason, provisional entries are listed,
the registry's shape is closed (sections, fitted entries, source references), owner-set ids
read back their values, and ``check_sources`` reports every ``source`` entry whose file
value differs or cannot be read.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from mailroom_common.errors import ConfigError
from mailroom_common.thresholds import CostEntry, Registry, check_sources, load_registry, registry_sha256


def _registry(**sections: Any) -> dict[str, Any]:
    """A minimal valid registry document with ``sections`` laid over it."""
    doc: dict[str, Any] = {
        "schema": "mailroom.thresholds/v2",
        "costs": {
            "units": "review",
            "wrong_archive": {"value": 20, "provisional": True, "sweep": [5, 20], "reason": "placeholder"},
        },
        "method": {"folds": {"value": 5, "reason": "five folds"}},
        "fitted": {"route.archive_cutoff": {"per": "class", "fit": "cost_min", "score": "confidence"}},
        "measures": {},
        "policy": {},
        "targets": {},
    }
    doc.update(sections)
    return doc


def _write(path: Path, doc: dict[str, Any]) -> Path:
    path.write_text(yaml.safe_dump(doc, sort_keys=False), encoding="utf-8")
    return path


def _load(tmp_path: Path, **sections: Any) -> Registry:
    return load_registry(_write(tmp_path / "thresholds.yaml", _registry(**sections)))


@pytest.mark.parametrize(
    ("section", "entry"),
    [
        ("costs", {"value": 2}),
        ("method", {"value": 42, "reason": ""}),
        ("policy", {"value": 0.02, "reason": "   ", "source_doc": "docs/x.md"}),
        ("targets", {"value": 0.9, "reason": "first line\nsecond line"}),
    ],
    ids=["costs-absent", "method-empty", "policy-blank", "targets-two-lines"],
)
def test_owner_set_entry_without_reason_is_refused(
    tmp_path: Path, section: str, entry: dict[str, Any]
) -> None:
    sections = _registry()
    body = dict(sections[section])
    body["desk.sample.rate"] = entry
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, **{section: body})
    assert f"{section}.desk.sample.rate" in str(info.value)
    assert "reason" in str(info.value)


def test_provisional_ids_lists_marked_entries(tmp_path: Path) -> None:
    """Only marked entries, from every owner-set section, sorted by id (not by section).

    An entry with no ``provisional`` key is not provisional (``scoring.c``): the default is false.
    """
    registry = _load(
        tmp_path,
        method={"seed": {"value": 42, "reason": "r", "provisional": True}},
        measures={
            "scoring.c": {"value": 0.5, "reason": "r"},
            "scoring.a": {"value": 0.6, "reason": "r", "provisional": False},
            "scoring.b": {"value": 0.7, "reason": "r", "provisional": True},
        },
        policy={"desk.rate": {"value": 0.02, "reason": "r", "provisional": True}},
    )
    assert registry.provisional_ids() == [
        "costs.wrong_archive",
        "measures.scoring.b",
        "method.seed",
        "policy.desk.rate",
    ]


def test_registry_sha256_is_the_hash_of_the_file_bytes(tmp_path: Path) -> None:
    path = _write(tmp_path / "thresholds.yaml", _registry())
    assert registry_sha256(path) == hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.mark.parametrize("schema", ["mailroom.thresholds/v1", "mailroom.thresholds/v3"])
def test_a_registry_not_written_for_v2_is_refused(tmp_path: Path, schema: str) -> None:
    """v2 added the per-subclass band fit; a v1 registry predates it and is not read as v2."""
    with pytest.raises(ConfigError):
        load_registry(_write(tmp_path / "thresholds.yaml", {**_registry(), "schema": schema}))


def test_unknown_section_is_refused(tmp_path: Path) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, cutoffs={"x": {"value": 1, "reason": "r"}})
    assert "cutoffs" in str(info.value)


@pytest.mark.parametrize("missing", ["per", "fit", "score"])
def test_fitted_entry_needs_per_fit_score(tmp_path: Path, missing: str) -> None:
    entry = {"per": "class", "fit": "cost_min", "score": "specialist_confidence"}
    del entry[missing]
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, fitted={"route.judge_band": entry})
    assert f"route.judge_band.{missing}" in str(info.value)


@pytest.mark.parametrize(
    ("per", "fit", "loads"),
    [
        ("class", "cost_min", True),
        ("subclass", "cost_min_band", True),
        ("document", "cost_min", False),
        ("class", "by_hand", False),
    ],
)
def test_fitted_entry_names_a_known_grain_and_fit(tmp_path: Path, per: str, fit: str, loads: bool) -> None:
    """A fitted entry is per class or per subclass, by a cost-minimising cutoff or band (judge band
    design, section 5); any other grain or fit is refused naming the entry."""
    entry = {"per": per, "fit": fit, "score": "specialist_confidence"}
    if loads:
        assert _load(tmp_path, fitted={"route.judge_band": entry}).fitted["route.judge_band"].fit == fit
        return
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, fitted={"route.judge_band": entry})
    assert "route.judge_band" in str(info.value)


@pytest.mark.parametrize(
    "entry",
    [
        {"value": 0.6, "reason": "r", "source": "a.yaml"},
        {"value": 0.6, "reason": "r", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source": "a.yaml", "key": "a.b", "source_doc": "docs/x.md"},
        {"value": 0.6, "reason": "r", "source": "a.yaml", "key": "a..b"},
        {"value": 0.6, "reason": "r", "source": "/etc/a.yaml", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source": "config/../../a.yaml", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source": "", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source": "config\\a.yaml", "key": "a.b"},
        {"value": 0.6, "reason": "r", "source_doc": ""},
        {"value": 0.6, "reason": "r", "source_doc": "../docs/x.md"},
    ],
    ids=[
        "source-without-key",
        "key-without-source",
        "source-and-source-doc",
        "empty-key-part",
        "absolute-source",
        "parent-source",
        "empty-source",
        "backslash-source",
        "empty-source-doc",
        "parent-source-doc",
    ],
)
def test_source_reference_must_be_a_file_and_dotted_key_or_a_doc(
    tmp_path: Path, entry: dict[str, Any]
) -> None:
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, measures={"scoring.x": entry})
    assert "measures.scoring.x" in str(info.value)


_HUGE = int("1" + "0" * 400)  # an integer no float can hold


@pytest.mark.parametrize(
    ("section", "value"),
    [
        ("method", []),
        ("measures", _HUGE),
        ("measures", [0.5, _HUGE]),
        ("method", 2**53 + 1),
        ("costs", [1, 2]),
    ],
    ids=["empty-list", "overflow", "overflow-in-list", "inexact-whole-number", "cost-list"],
)
def test_value_must_be_a_finite_number_or_non_empty_list(tmp_path: Path, section: str, value: Any) -> None:
    """A cost is one number; any other value is a finite number or a non-empty list of them."""
    body = dict(_registry()[section])
    body["x"] = {"value": value, "reason": "r"}
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, **{section: body})
    assert ".x.value" in str(info.value)


def test_provisional_cost_without_a_sweep_is_refused(tmp_path: Path) -> None:
    """The fit sweeps every provisional cost (threshold method design, section 3, step 5)."""
    costs = {"units": "review", "wrong_archive": {"value": 20, "provisional": True, "reason": "r"}}
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, costs=costs)
    assert "sweep" in str(info.value)
    costs["wrong_archive"] = {"value": 20, "reason": "set by the owner"}
    assert _load(tmp_path, costs=costs).value("costs.wrong_archive") == 20


def test_values_and_sweeps_cannot_be_mutated_through_the_registry(tmp_path: Path) -> None:
    registry = _load(tmp_path, measures={"scoring.band": {"value": [0.5, 0.85], "reason": "r"}})
    registry.value("measures.scoring.band").append(1.0)  # type: ignore[union-attr]
    assert registry.value("measures.scoring.band") == [0.5, 0.85]
    entry = registry.owner_entries()["costs.wrong_archive"]
    assert isinstance(entry, CostEntry)
    with pytest.raises(AttributeError):
        entry.sweep.append(1.0)  # type: ignore[attr-defined]
    assert isinstance(registry.owner_entries()["measures.scoring.band"].value, tuple)


@pytest.mark.parametrize(
    ("section", "key"),
    [("policy", "Desk.rate"), ("measures", "scoring..x"), ("fitted", "route archive")],
    ids=["upper-case", "empty-part", "space"],
)
def test_entry_id_must_be_a_dotted_key(tmp_path: Path, section: str, key: str) -> None:
    entry: dict[str, Any] = {"value": 0.5, "reason": "r"}
    if section == "fitted":
        entry = {"per": "class", "fit": "cost_min", "score": "confidence"}
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, **{section: {key: entry}})
    assert repr(key) in str(info.value)


def test_value_reads_owner_set_ids_and_refuses_the_rest(tmp_path: Path) -> None:
    registry = _load(tmp_path, measures={"scoring.band": {"value": [0.5, 0.85], "reason": "r"}})
    assert registry.value("costs.wrong_archive") == 20.0
    folds = registry.value("method.folds")  # a whole number reads back exactly, as an int
    assert folds == 5 and isinstance(folds, int)
    assert registry.value("measures.scoring.band") == [0.5, 0.85]
    for entry_id in ("fitted.route.archive_cutoff", "costs.units", "costs.missing", "nowhere"):
        with pytest.raises(ConfigError, match="no owner-set entry"):
            registry.value(entry_id)


_numbers = st.floats(allow_nan=False, allow_infinity=False, width=64) | st.integers(-(2**53), 2**53)
_values = _numbers | st.lists(_numbers, min_size=1, max_size=3)


@settings(max_examples=60, suppress_health_check=[HealthCheck.function_scoped_fixture], deadline=None)
@given(registered=_values, in_file=_values)
def test_source_mismatch_names_entry_and_both_values(tmp_path: Path, registered: Any, in_file: Any) -> None:
    """check_sources is empty exactly when the file holds the registered value; otherwise one
    message names the entry and both values."""
    _write(tmp_path / "scoring.yaml", {"thresholds": {"list_match_threshold": in_file}})
    registry = _load(
        tmp_path,
        measures={
            "scoring.list_match_threshold": {
                "value": registered,
                "reason": "r",
                "source": "scoring.yaml",
                "key": "thresholds.list_match_threshold",
            }
        },
    )
    same = registered == in_file  # numbers or lists of them; ints compare exactly, -0.0 == 0.0
    messages = check_sources(registry, tmp_path)
    if same:
        assert messages == []
    else:
        assert len(messages) == 1
        assert "measures.scoring.list_match_threshold" in messages[0]
        assert repr(registry.value("measures.scoring.list_match_threshold")) in messages[0]
        assert repr(in_file) in messages[0]


@pytest.mark.parametrize(
    ("file_text", "expected"),
    [
        (None, "cannot read"),
        ("thresholds: {other: 0.6}\n", "no key thresholds.list_match_threshold"),
        ("thresholds: [0.6]\n", "no key thresholds.list_match_threshold"),
        ("thresholds: 0.6\n", "no key thresholds.list_match_threshold"),
        ("thresholds: {list_match_threshold: true}\n", "not a finite number"),
        ("thresholds: {list_match_threshold: '0.6'}\n", "not a finite number"),
        ("thresholds: {list_match_threshold: 0.6\n", "cannot read"),
        (f"thresholds: {{list_match_threshold: {_HUGE}}}\n", "not a finite number"),
        (f"thresholds: {{list_match_threshold: {2**53 + 1}}}\n", "not a finite number"),
        ("thresholds: {list_match_threshold: " + "[" * 5000 + "]" * 5000 + "}\n", "cannot read"),
        ("thresholds: {list_match_threshold: {note: zq-file-text-77}}\n", "not a finite number: dict"),
    ],
    ids=[
        "file-missing",
        "key-missing",
        "path-through-list",
        "path-through-scalar",
        "bool",
        "string",
        "bad-yaml",
        "overflow",
        "inexact-whole-number",
        "too-deep",
        "mapping-with-text",
    ],
)
def test_unreadable_source_is_reported_not_raised(
    tmp_path: Path, file_text: str | None, expected: str
) -> None:
    if file_text is not None:
        (tmp_path / "scoring.yaml").write_text(file_text, encoding="utf-8")
    registry = _load(
        tmp_path,
        measures={
            "scoring.list_match_threshold": {
                "value": 0.6,
                "reason": "r",
                "source": "scoring.yaml",
                "key": "thresholds.list_match_threshold",
            }
        },
    )
    messages = check_sources(registry, tmp_path)
    assert len(messages) == 1
    assert messages[0].startswith("measures.scoring.list_match_threshold: ")
    assert expected in messages[0]
    assert "zq-file-text" not in messages[0]  # a file's text is never echoed


@pytest.mark.parametrize(
    "file_doc",
    [
        {"contracts": {"mail.urgency": {"credit": [1.0, 0.25]}}},
        {"contracts": {"mail": {"urgency.credit": [1.0, 0.25]}}},
    ],
    ids=["dotted-mapping-key", "dotted-leaf-key"],
)
def test_source_key_reaches_a_mapping_key_that_holds_dots(tmp_path: Path, file_doc: dict[str, Any]) -> None:
    """The field contracts are keyed ``<class>.<field>``: their numbers are still read and compared."""
    _write(tmp_path / "contracts.yaml", file_doc)
    entry = {
        "value": [1.0, 0.5],
        "reason": "r",
        "source": "contracts.yaml",
        "key": "contracts.mail.urgency.credit",
    }
    messages = check_sources(_load(tmp_path, measures={"c": entry}), tmp_path)
    assert len(messages) == 1 and "differs" in messages[0] and "[1.0, 0.25]" in messages[0]


def test_source_resolving_outside_root_is_reported_not_read(tmp_path: Path) -> None:
    root = tmp_path / "root"
    root.mkdir()
    (tmp_path / "outside.yaml").write_text("k: 0.6\n", encoding="utf-8")
    (root / "linked.yaml").symlink_to(tmp_path / "outside.yaml")
    registry = load_registry(
        _write(
            root / "thresholds.yaml",
            _registry(measures={"a": {"value": 0.6, "reason": "r", "source": "linked.yaml", "key": "k"}}),
        )
    )
    assert check_sources(registry, root) == ["measures.a: linked.yaml resolves outside the root"]


@pytest.mark.parametrize("python_311_resolve", [False, True], ids=["real-loop", "resolve-raises-as-on-3.11"])
def test_source_in_a_symlink_loop_is_reported_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, python_311_resolve: bool
) -> None:
    """Regression (bot review of #61): on Python 3.11 resolving a looping link raises
    RuntimeError, which escaped check_sources."""
    (tmp_path / "loop.yaml").symlink_to(tmp_path / "loop.yaml")
    registry = _load(
        tmp_path, measures={"a": {"value": 0.6, "reason": "r", "source": "loop.yaml", "key": "k"}}
    )
    if python_311_resolve:
        real_resolve = Path.resolve

        def resolve(self: Path, strict: bool = False) -> Path:
            if self.name == "loop.yaml":
                raise RuntimeError("Symlink loop")
            return real_resolve(self, strict=strict)

        monkeypatch.setattr(Path, "resolve", resolve)
    assert check_sources(registry, tmp_path) == ["measures.a: cannot read loop.yaml"]


@pytest.mark.parametrize(
    ("reference", "refused"),
    [
        ({"source": "scoring\x00.yaml", "key": "a.b"}, True),
        ({"source_doc": "docs/x\x00.md"}, True),
        ({"source": "scoring.yaml", "key": "a.b"}, False),
        ({"source_doc": "docs/x.md"}, False),
    ],
    ids=["nul-source", "nul-source-doc", "valid-source", "valid-source-doc"],
)
def test_source_path_with_a_nul_character_is_refused_at_load(
    tmp_path: Path, reference: dict[str, Any], refused: bool
) -> None:
    """Regression (bot review of #61): a NUL in a path was accepted at load and later made
    resolving it raise ValueError. The valid paths are the control."""
    entry = {"value": 0.6, "reason": "r", **reference}
    if not refused:
        assert _load(tmp_path, measures={"scoring.x": entry}) is not None
        return
    with pytest.raises(ConfigError) as info:
        _load(tmp_path, measures={"scoring.x": entry})
    assert "measures.scoring.x" in str(info.value)


def test_source_that_cannot_be_resolved_is_reported_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (bot review of #61): resolving a path can raise ValueError (an embedded NUL
    byte); check_sources reports it as an unreadable source and goes on to the next entry, whose
    differing value is still reported (bot review of #61: a matching second entry could not tell
    an early return from a recovery)."""
    (tmp_path / "good.yaml").write_text("k: 0.7\n", encoding="utf-8")
    registry = _load(
        tmp_path,
        measures={
            "a": {"value": 0.6, "reason": "r", "source": "bad.yaml", "key": "k"},
            "b": {"value": 0.6, "reason": "r", "source": "good.yaml", "key": "k"},
        },
    )
    real_resolve = Path.resolve

    def resolve(self: Path, strict: bool = False) -> Path:
        if self.name == "bad.yaml":
            raise ValueError("embedded null byte")
        return real_resolve(self, strict=strict)

    monkeypatch.setattr(Path, "resolve", resolve)
    assert check_sources(registry, tmp_path) == [
        "measures.a: cannot read bad.yaml",
        "measures.b: registry value 0.6 differs from good.yaml k = 0.7",
    ]


def test_source_with_an_oversized_integer_does_not_stop_the_check(tmp_path: Path) -> None:
    """Regression (bot review of #61): an integer of 5000 digits makes the YAML loader raise
    ValueError (Python's int conversion limit); that entry is reported as unreadable and the
    next one is still checked (here it differs, so it adds its own message)."""
    (tmp_path / "huge.yaml").write_text("k: " + "9" * 5000 + "\n", encoding="utf-8")
    (tmp_path / "good.yaml").write_text("k: 0.7\n", encoding="utf-8")
    registry = _load(
        tmp_path,
        measures={
            "a": {"value": 0.6, "reason": "r", "source": "huge.yaml", "key": "k"},
            "b": {"value": 0.6, "reason": "r", "source": "good.yaml", "key": "k"},
        },
    )
    assert check_sources(registry, tmp_path) == [
        "measures.a: cannot read huge.yaml",
        "measures.b: registry value 0.6 differs from good.yaml k = 0.7",
    ]


def test_a_registry_with_an_oversized_integer_is_a_config_error(tmp_path: Path) -> None:
    """Regression (bot review of #61): an integer past Python's int conversion limit in the
    registry itself raised ValueError, not the ConfigError load_registry documents."""
    path = tmp_path / "thresholds.yaml"
    text = "schema: mailroom.thresholds/v1\nmethod:\n  folds: {value: " + "9" * 5000 + "}\n"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(ConfigError):
        load_registry(path)


def test_a_key_too_deep_to_look_up_is_reported_not_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Regression (bot review of #61): a key with about 1000 dotted segments can exhaust the
    recursion of the dotted-key lookup; check_sources reports that entry and checks the next one.
    The recursion limit is injected as a fault on the first entry's key."""
    import mailroom_common.thresholds as thresholds

    (tmp_path / "good.yaml").write_text("k: 0.7\ndeep: 0.6\n", encoding="utf-8")
    registry = _load(
        tmp_path,
        measures={
            "a": {"value": 0.6, "reason": "r", "source": "good.yaml", "key": "deep"},
            "b": {"value": 0.6, "reason": "r", "source": "good.yaml", "key": "k"},
        },
    )
    real_lookup = thresholds._lookup

    def lookup(data: Any, key: str) -> tuple[bool, Any]:
        if key == "deep":
            raise RecursionError("maximum recursion depth exceeded")
        return real_lookup(data, key)

    monkeypatch.setattr(thresholds, "_lookup", lookup)
    assert check_sources(registry, tmp_path) == [
        "measures.a: good.yaml deep is nested too deeply to look up",
        "measures.b: registry value 0.6 differs from good.yaml k = 0.7",
    ]
