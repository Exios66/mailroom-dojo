"""Scoring one extraction: every expected field by its type, the factuality audit and the trace.

:func:`score_extraction` is the entry point. It reads every rule from the
:class:`~mailroom_dojo.profile.models.ScoringProfile` it is given: the class's field
types, label vocabularies, row variants, which fields compare by containment or are
scored by recall, the never-scored and retired keys, the judge-review band, the list
match threshold, the audit coverage and the trace capture options.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import EllipsisType
from typing import TYPE_CHECKING, Any, Literal

from ..measures.measure import LABEL_TIERS
from ..normalization.dates import expected_date_is_null, parse_date_parts
from ..profile.field_types import CLOSED_TYPES, element_type, is_entity_list
from ..values.emptiness import is_empty_value, parse_json_container
from ..values.summation import compensated_sum
from .applicability import SchemaMismatchError, ScoringSchema, check_scoring_schema
from .audits import audit_list_field, audit_scalar_field, field_audit_support
from .entity_lists import EntityListScore, as_list, element_scorer, score_entity_list
from .row_variants import (
    active_row_variant,
    documented_absent_additions,
    is_unstated_marker,
    marker_from_fallback,
    variant_field_type,
)
from .scorer_registry import (
    NO_PREDICTION,
    FieldScorerRegistry,
    UnknownFieldTypeError,
    UnscorableExpected,
    heuristic_field_type,
)
from .similarity_backend import EmbeddingRescue, SimilarityBackend, SimilarityFallback
from .trace_capture import TRACE_FIELDS, capture_trace

if TYPE_CHECKING:
    from ..profile.models import ScoringProfile

__all__ = [
    "CONTAINMENT_TYPES",
    "ExtractionScoreResult",
    "MissingTierError",
    "UnmappedFieldError",
    "field_is_ambiguous",
    "is_accepted_unscored_field",
    "is_never_scored_field",
    "score_extraction",
    "score_field",
]

UnknownFieldTypePolicy = Literal["error", "score_as_name"]

#: Field types that ``compare: containment`` turns into containment scoring.
CONTAINMENT_TYPES: frozenset[str] = frozenset({"name", "free_text", "containment"})

#: The type an unregistered field type is scored as under ``unknown_field_types="score_as_name"``.
_NAME_TYPE = "name"


class UnmappedFieldError(LookupError):
    """An expected key has no field type and the profile's ``unmapped_fields`` policy is ``error``."""


class MissingTierError(ValueError):
    """``expected_tiers`` was given but a scored field has no tier, or a tier outside ``LABEL_TIERS``."""


@dataclass(frozen=True)
class ExtractionScoreResult:
    """The scores of one extraction.

    ``field_scores`` holds one score per scored field (four places);
    ``overall_score`` is their mean (None when no field was scored);
    ``ambiguous_fields`` are the fields in the judge-review band;
    ``entity_list_scores`` and ``entity_list_audit`` hold the list metrics and the
    per-field factuality audits; ``trace`` is the captured confidence and reasoning.

    With a schema (``score_extraction(schema=...)``): ``schema_id`` and ``schema_hash``
    name the effective schema scored against, ``schema_warnings`` carries its warnings
    (a subclass with no lineage of its own scored on the class core), and
    ``not_requested_fields`` lists the
    expected fields outside it (never scored). With ``expected_tiers``: ``field_tiers``
    gives each scored field's label tier, and :attr:`overall_by_tier` the mean per tier.
    :meth:`to_dict` adds these keys only when they were asked for, so a call without them
    serializes as before.

    ``unscorable_label_fields`` lists, sorted, the expected fields whose scorer could not read the
    label (:class:`~.scorer_registry.UnscorableExpected`, such as a ratio collar): they are in neither
    ``field_scores`` nor the mean. :meth:`to_dict` adds the key only when the list is non-empty.

    Reports that :meth:`to_dict` does not serialize: ``similarity_fallbacks`` (every
    time an embedding backend's answer was not used) and ``field_type_fallbacks``
    (fields whose unregistered type was scored as ``name``, by request).
    """

    class_key: str
    field_scores: dict[str, float]
    overall_score: float | None
    ambiguous_fields: list[str]
    entity_list_scores: dict[str, EntityListScore] = field(default_factory=dict)
    entity_list_audit: dict[str, dict[str, Any]] = field(default_factory=dict)
    trace: dict[str, Any] | None = None
    similarity_fallbacks: tuple[SimilarityFallback, ...] = ()
    field_type_fallbacks: dict[str, str] = field(default_factory=dict)
    schema_id: str | None = None
    schema_hash: str | None = None
    not_requested_fields: tuple[str, ...] = ()
    schema_warnings: tuple[str, ...] = ()
    field_tiers: dict[str, str] | None = None
    unscorable_label_fields: tuple[str, ...] = ()

    @property
    def label_tiers(self) -> frozenset[str]:
        """The tiers of the scored fields (empty without ``expected_tiers``): the ``label_tiers`` of a
        ``Measure`` built from this result's ``overall_score``, which pools every scored field."""
        return frozenset(self.field_tiers.values()) if self.field_tiers is not None else frozenset()

    @property
    def overall_by_tier(self) -> dict[str, float] | None:
        """The mean field score of each label tier present, four places (None without ``expected_tiers``).

        Silver fields get their own number here; they are never pooled into a gold or
        ground-truth one (ADR-0011)."""
        if self.field_tiers is None:
            return None
        by_tier: dict[str, list[float]] = {}
        for name, score in self.field_scores.items():
            by_tier.setdefault(self.field_tiers[name], []).append(score)
        return {
            tier: round(compensated_sum(scores) / len(scores), 4) for tier, scores in sorted(by_tier.items())
        }

    @property
    def needs_judge_review(self) -> bool:
        """True when any field score is in the judge-review band."""
        return bool(self.ambiguous_fields)

    @property
    def audit_support(self) -> dict[str, Any]:
        """The audits summarized one vote per audited field (see :func:`~.audits.field_audit_support`)."""
        return field_audit_support(self.entity_list_audit)

    @property
    def overall_verified_precision(self) -> float | None:
        """Mean ``verified_precision`` of the audited fields with a prediction, four places (None when there
        is none)."""
        values = [
            audit["verified_precision"]
            for audit in self.entity_list_audit.values()
            if audit.get("n_predicted")
        ]
        return round(compensated_sum(values) / len(values), 4) if values else None

    @property
    def matcher_fallbacks(self) -> dict[str, str]:
        """``{field: reason}`` for every list field the greedy matcher scored because scipy was
        unavailable."""
        return {
            name: score.matcher_fallback
            for name, score in self.entity_list_scores.items()
            if score.matcher_fallback is not None
        }

    def to_dict(self) -> dict[str, Any]:
        """Serialize for run logs: class, field scores, overall score, ambiguous fields, list scores, audits,
        trace."""
        out: dict[str, Any] = {
            "doc_class": self.class_key,
            "field_scores": self.field_scores,
            "overall_score": self.overall_score,
            "ambiguous_fields": self.ambiguous_fields,
            "entity_list_scores": {name: score.to_dict() for name, score in self.entity_list_scores.items()},
            "entity_list_audit": self.entity_list_audit,
            "trace": self.trace,
        }
        if self.schema_id is not None:
            out["schema"] = {"id": self.schema_id, "hash": self.schema_hash}
            out["not_requested_fields"] = list(self.not_requested_fields)
            out["schema_warnings"] = list(self.schema_warnings)
        if self.field_tiers is not None:
            out["field_tiers"] = dict(self.field_tiers)
            out["overall_by_tier"] = self.overall_by_tier
        if self.unscorable_label_fields:
            out["unscorable_label_fields"] = list(self.unscorable_label_fields)
        return out


def field_is_ambiguous(profile: ScoringProfile, field_type: str, score: float) -> bool:
    """True when a ``field_type`` field scoring ``score`` belongs in the judge-review band.

    The field type's own band in ``thresholds.type_bands`` applies first, then its
    namespace's (``entity_list`` for ``entity_list:name``), then the global
    half-open ``ambiguous_band``.
    """
    return profile.thresholds.is_ambiguous(field_type, score)


def score_field(
    profile: ScoringProfile,
    field_type: str,
    predicted: object,
    expected: object,
    *,
    recall_coverage: bool = False,
    rescue: EmbeddingRescue | None = None,
    registry: FieldScorerRegistry | None = None,
    unknown_type_as: str | None = None,
    fallback_matcher: Literal["greedy"] | None = None,
) -> float | EntityListScore:
    """Score one field: a float for a scalar type, an :class:`EntityListScore` for an entity list.

    An unregistered type raises :class:`UnknownFieldTypeError` unless
    ``unknown_type_as`` names a registered type to score it as. A plug-in that cannot read
    ``expected`` raises :class:`~.scorer_registry.UnscorableExpected` out of this call (for a
    list, when it cannot read any one expected item); :func:`score_extraction` checks for that
    first and lists the field as unscorable. A profile cannot type a list of a scalar-only type
    (``entity_list:ratio``); a caller's own registry and field types can.
    """
    registry = registry if registry is not None else FieldScorerRegistry.for_profile(profile)
    if is_entity_list(field_type):
        return score_entity_list(
            profile,
            element_type(field_type),
            predicted,
            expected,
            recall_coverage=recall_coverage,
            rescue=rescue,
            registry=registry,
            fallback_matcher=fallback_matcher,
            unknown_type_as=unknown_type_as,
        )
    return element_scorer(registry, field_type, unknown_type_as)(predicted, expected, rescue)


def _class_key_text(class_key: object) -> str:
    """A class key as written for case-insensitive lookups: an enum's value, stripped and lowercased."""
    return str(getattr(class_key, "value", class_key) or "").strip().lower()


def is_accepted_unscored_field(
    profile: ScoringProfile, class_key: object, key: str, field_types: Mapping[str, str] | None = None
) -> bool:
    """True for a key the class accepts in a prediction but never scores, unless ``field_types`` names it.

    The class is looked up case-insensitively.
    """
    spec = profile.class_spec(_class_key_text(class_key))
    return spec is not None and key in spec.accepted_unscored_fields and key not in (field_types or {})


def is_never_scored_field(profile: ScoringProfile, key: str) -> bool:
    """True for a model trace key (``confidence``, ``reasoning``) or a key the profile never scores."""
    return key in TRACE_FIELDS or key in profile.never_scored_fields


def _mapping_or_empty(value: object, name: str) -> dict[str, Any]:
    """A falsy value as an empty dict, a mapping as a dict; anything else is a ``TypeError``."""
    if not value:
        return {}
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} must be a mapping of field names to values, got {type(value).__name__}")
    return dict(value)


def _checked_field_types(
    field_types: Mapping[str, str], registry: FieldScorerRegistry, unknown_field_types: UnknownFieldTypePolicy
) -> tuple[dict[str, str], dict[str, str]]:
    """Validate a caller's field-type map; return it as a dict with the fields that fall back to ``name``."""
    if not isinstance(field_types, Mapping):
        raise TypeError(
            f"field_types must be a mapping of field names to types, got {type(field_types).__name__}"
        )
    type_map = dict(field_types)
    not_text = {name: field_type for name, field_type in type_map.items() if not isinstance(field_type, str)}
    if not_text:
        raise TypeError(f"field_types values must be field type names; not text: {not_text!r}")
    unknown = {name: field_type for name, field_type in type_map.items() if not registry.knows(field_type)}
    if unknown and unknown_field_types == "error":
        raise UnknownFieldTypeError(
            f"field_types names unregistered types {unknown!r}; registered: {sorted(registry.scalar_types)}"
        )
    return type_map, unknown


def _folded_label(
    profile: ScoringProfile, class_key: str, key: str, field_type: str, expected: object
) -> object:
    """The label as a field of ``field_type`` scores it: folded onto the vocabulary for a closed type."""
    if field_type in CLOSED_TYPES and class_key:
        return profile.canonical_label(class_key, key, expected) or expected
    return expected


def _reads_label(registry: FieldScorerRegistry, field_type: str, expected: object) -> bool:
    """Whether the field's scorer can read the label ``expected``, judged from the label alone.

    Only a plug-in may refuse a label (:class:`~.scorer_registry.UnscorableExpected`), so a
    built-in or unregistered type reads every label. A plug-in is probed by scoring
    :data:`~.scorer_registry.NO_PREDICTION` against the label (against each item, as text, as
    :func:`~.entity_lists.score_entity_list` reads them, for a list) and its score is discarded:
    the plug-in stays the only judge of what it can read, and the answer is the same whether a
    prediction exists or not. A list with one unreadable item is unreadable as a whole. Any other
    error the probe raises (a plug-in written for text, calling ``predicted.strip()``) reads as
    "label readable", so such a plug-in is scored as before; the probe is the only call guarded so.
    """
    is_list = is_entity_list(field_type)
    scalar_type = element_type(field_type) if is_list else field_type
    if not registry.is_plugin(scalar_type):
        return True
    scorer = registry.scalar_scorer(scalar_type)
    labels = [str(item) for item in as_list(expected)] if is_list else [expected]
    for label in labels:
        try:
            scorer(NO_PREDICTION, label, None)
        except UnscorableExpected:
            return False
        except Exception:  # noqa: BLE001 - a plug-in that cannot take the sentinel reads the label.
            continue
    return True


def score_extraction(
    profile: ScoringProfile,
    class_key: str,
    predicted: Mapping[str, Any] | None,
    expected: Mapping[str, Any] | None,
    *,
    field_types: Mapping[str, str] | None = None,
    doc_text: str | None = None,
    audit_predicted: Mapping[str, Any] | None = None,
    apply_variants: bool = True,
    similarity: SimilarityBackend | None = None,
    registry: FieldScorerRegistry | None = None,
    unknown_field_types: UnknownFieldTypePolicy = "error",
    fallback_matcher: Literal["greedy"] | None = None,
    schema: ScoringSchema | None = None,
    subclass: str | None | EllipsisType = ...,
    expected_tiers: Mapping[str, str] | None = None,
) -> ExtractionScoreResult:
    """Score one document's predicted fields against its expected fields.

    **Which fields are scored.** Every expected key with a value, except trace keys,
    the profile's ``never_scored_fields``, its ``retired_fields`` and the class's
    ``accepted_unscored_fields`` (both scored only when ``field_types`` names them).
    JSON container texts are parsed on both sides. An empty expectation (None, blank,
    an empty container, "null", "n/a") is not a requirement and is skipped, except a
    row variant's documented-absent field. ``field_types=None`` takes the class's
    field types from the profile (``KeyError`` for a class the profile lacks); an
    explicit map is used as given. A key the map does not type takes the type of a
    field some row variant adds, else follows the profile's ``unmapped_fields``
    policy (typed by its name, skipped, or :class:`UnmappedFieldError`).

    **How.** A value of a closed type (``label``, ``matching_right_period_ordinal``; the
    field has a vocabulary) folds onto its vocabulary token first (an unfoldable value is
    kept as written). A missing prediction scores 0.0, except a date whose
    expectation states no date (1.0). A field with ``compare: containment`` and a
    name, free-text or containment type is scored by containment. Lists score F1, or
    recall when the field's coverage is ``recall``. Scores are rounded to four places;
    ``overall_score`` is their mean. Ambiguity is judged on the field type before the
    containment switch. When the field's scorer cannot read the expected value
    (:class:`~.scorer_registry.UnscorableExpected`), the field is listed in
    ``unscorable_label_fields`` and left out of ``field_scores`` and the mean, whether or not a
    prediction exists: a plug-in field's label is checked before the missing-prediction rule
    (the plug-in is probed with :data:`~.scorer_registry.NO_PREDICTION`; any other error the
    probe raises means the label is readable), on the field's type and on its
    ``predicted_value_type_override`` type alike, so the outcome never depends on the
    prediction. An entity list with one unreadable expected item is unscorable as a whole. A
    profile cannot type a list of a bundled type that refuses (the loader refuses
    ``entity_list:<type>`` for the ``SCALAR_ONLY_TYPES``); a code-supplied plug-in can refuse a
    label, and a list of it is then unscorable as a whole. The audit reads an unreadable label,
    or list item, as matching nothing, and a scalar label listed as unscorable matches nothing
    whatever type the audit compares under.

    **Row variants** (``apply_variants=True``, for expected values that are ground
    truth; see :mod:`.row_variants`). Documented-absent fields score 1.0 when the
    prediction is silent and 0.0 when it states something (nothing when there is no
    prediction at all); a key the expectation omits is added when the prediction
    states it. Field types are overridden, and an unstated marker is not scored.

    **Audit.** With ``profile.audit.enabled`` and a non-empty ``doc_text``, every field
    of the field-type map that ``audit_predicted`` (default: ``predicted``) fills is
    audited, scored or not. A closed-type audit that fails is retried on folded labels.

    **Options.** ``similarity`` is an embedding backend for rescue (the profile must
    enable embeddings); failures are reported on the result. An unregistered type in
    ``field_types`` raises :class:`UnknownFieldTypeError` unless
    ``unknown_field_types="score_as_name"``, which scores it as ``name`` and reports
    it. ``fallback_matcher="greedy"`` lets lists use the greedy matcher when scipy is
    unavailable, reported per list.

    **Schema** (gold gate design, section 1; see :mod:`.applicability`). ``schema`` is the
    effective extraction schema of the document's *true* class and subclass, and
    ``subclass`` (required with a schema) is that labelled subclass (``ExpectedValues.subclass``;
    None for none). It is checked first (:func:`~.applicability.check_scoring_schema`: same
    class, resolved for that subclass, at least one field,
    selected, every field declared with the same type). An expected field outside it is
    not requested: listed in ``not_requested_fields``, never scored or audited, and no
    part of ``overall_score``. A field inside it is scored as usual, so a prediction that
    omits it (a misrouted document, for example) scores 0.0. Row variants apply inside
    the schema only: a documented-absent or variant-added field the schema does not
    request is not requested either. Without a schema every expected field is scored, as
    in the old Dojo.

    **Tiers** (ADR-0011). ``expected_tiers`` maps each expected field to its label tier
    (``gold``, ``ground_truth`` or ``silver``; ``ExpectedValues.field_tier``). The result
    then carries each scored field's tier and a mean per tier. A documented-absent field a
    row variant adds takes the tier of the variant's marker field. A scored field with no
    tier, or a tier outside the vocabulary, raises :class:`MissingTierError`.
    """
    if unknown_field_types not in ("error", "score_as_name"):
        raise ValueError(
            f"unknown_field_types must be 'error' or 'score_as_name', got {unknown_field_types!r}"
        )
    registry = registry if registry is not None else FieldScorerRegistry.for_profile(profile)
    if field_types is None:
        type_map = profile.field_types(class_key)
        field_type_fallbacks: dict[str, str] = {}
    else:
        type_map, field_type_fallbacks = _checked_field_types(field_types, registry, unknown_field_types)
    unknown_type_as = _NAME_TYPE if unknown_field_types == "score_as_name" else None
    rescue = EmbeddingRescue.from_profile(profile, similarity)
    if schema is not None and subclass is ...:
        raise TypeError(
            "score_extraction(schema=...) needs subclass=: the document's labelled subclass, or None"
        )
    requested = (
        check_scoring_schema(profile, class_key, schema, subclass=subclass)  # type: ignore[arg-type]
        if schema is not None
        else None
    )
    if schema is not None and field_types is not None:
        for schema_field in schema.fields:
            given = type_map.get(schema_field.name)
            if given is not None and given != schema_field.type:
                raise SchemaMismatchError(
                    f"field_types types {schema_field.name!r} as {given!r}; schema {schema.id!r} "
                    f"types it {schema_field.type!r}"
                )
    not_requested: list[str] = []
    tiers_in = dict(expected_tiers) if expected_tiers is not None else None
    if tiers_in is not None:
        unknown_tiers = {name: tier for name, tier in tiers_in.items() if tier not in LABEL_TIERS}
        if unknown_tiers:
            raise MissingTierError(
                f"expected_tiers holds tiers outside {', '.join(LABEL_TIERS)}: {unknown_tiers!r}"
            )

    # With a schema, a predicted field outside it says nothing about the requested fields.
    had_prediction = (
        bool(predicted) if requested is None else any(key in requested for key in predicted or {})
    )
    predicted = _mapping_or_empty(predicted, "predicted")
    expected = _mapping_or_empty(expected, "expected")
    audit_source = (
        predicted if audit_predicted is None else _mapping_or_empty(audit_predicted, "audit_predicted")
    )
    class_spec = profile.class_spec(class_key)
    active = active_row_variant(class_spec, expected) if apply_variants else None

    field_scores: dict[str, float] = {}
    unscorable: list[str] = []
    ambiguous: list[str] = []
    entity_list_scores: dict[str, EntityListScore] = {}
    entity_list_audit: dict[str, dict[str, Any]] = {}

    expected_items = list(expected.items()) + documented_absent_additions(
        active, expected, predicted, type_map
    )
    for key, expected_value in expected_items:
        if is_never_scored_field(profile, key):
            continue
        if requested is not None and key not in requested:
            # Only labelled fields are listed; a variant addition exists only because of the prediction.
            if key in expected and key not in not_requested:
                not_requested.append(key)
            continue
        if key in profile.retired_fields and key not in type_map:
            continue
        if is_accepted_unscored_field(profile, class_key, key, type_map):
            continue
        if is_unstated_marker(active, key, predicted):
            continue
        expected_value = parse_json_container(expected_value)
        if is_empty_value(expected_value):
            if active is not None and key in active.variant.documented_absent_fields and had_prediction:
                absent_prediction = parse_json_container(predicted.get(key))
                if isinstance(absent_prediction, (list, tuple)):
                    absent_prediction = [item for item in absent_prediction if not is_empty_value(item)]
                field_scores[key] = 1.0 if is_empty_value(absent_prediction) else 0.0
            continue

        field_type = type_map.get(key) or variant_field_type(profile, class_spec, key)
        if not field_type:
            if profile.unmapped_fields == "skip":
                continue
            if profile.unmapped_fields == "error":
                raise UnmappedFieldError(
                    f"expected field {key!r} of class {class_key!r} has no field type and the profile "
                    f"{profile.client!r} refuses unmapped fields"
                )
            field_type = heuristic_field_type(key, expected_value)
        if active is not None and key in active.variant.field_type_overrides:
            field_type = active.variant.field_type_overrides[key]
        field_spec = class_spec.field(key) if class_spec is not None else None
        type_override = field_spec.predicted_value_type_override if field_spec is not None else None
        # Every type the field can be scored as judges the label, so whether it is unscorable does
        # not depend on the prediction (which picks the override type).
        label_types = [field_type] if type_override is None else [field_type, type_override.field_type]
        if not all(
            _reads_label(
                registry, label_type, _folded_label(profile, class_key, key, label_type, expected_value)
            )
            for label_type in label_types
        ):
            # Decided before the missing-prediction branch, so a missing prediction on a label no
            # scorer can read is unscorable too, not 0.0.
            unscorable.append(key)
            continue
        if type_override is not None and type_override.matches(parse_json_container(predicted.get(key))):
            field_type = type_override.field_type
        review_type = field_type

        predicted_value = predicted.get(key)
        if predicted_value is not None:
            predicted_value = parse_json_container(predicted_value)
        if field_type in CLOSED_TYPES and class_key:
            expected_value = profile.canonical_label(class_key, key, expected_value) or expected_value
            if predicted_value is not None:
                predicted_value = profile.canonical_label(class_key, key, predicted_value) or predicted_value
        read_from_fallback, fallback_value = marker_from_fallback(class_spec, key, predicted_value, predicted)
        if read_from_fallback:
            predicted_value = fallback_value

        if predicted_value is None:
            states_no_date = (
                field_type == "date"
                and parse_date_parts(str(expected_value)) is None
                and expected_date_is_null(str(expected_value))
            )
            score = 1.0 if states_no_date else 0.0
        else:
            variant = active.variant if active is not None else None
            if field_type in CONTAINMENT_TYPES and profile.compares_by_containment(class_key, key, variant):
                field_type = "containment"
            result = score_field(
                profile,
                field_type,
                predicted_value,
                expected_value,
                recall_coverage=profile.scores_coverage_by_recall(class_key, key, variant),
                rescue=rescue,
                registry=registry,
                unknown_type_as=unknown_type_as,
                fallback_matcher=fallback_matcher,
            )
            if isinstance(result, EntityListScore):
                result = result.named(key)
                entity_list_scores[key] = result
                score = result.score
            else:
                score = result
        score = round(score, 4)
        field_scores[key] = score
        if field_is_ambiguous(profile, review_type, score):
            ambiguous.append(key)

    if profile.audit.enabled and doc_text:
        for key, field_type in sorted(type_map.items()):
            if requested is not None and key not in requested:
                continue
            predicted_value = parse_json_container(audit_source.get(key))
            if (
                is_empty_value(predicted_value)
                or key in entity_list_audit
                or is_never_scored_field(profile, key)
            ):
                continue
            if is_entity_list(field_type):
                entity_list_audit[key] = audit_list_field(
                    profile,
                    element_type(field_type),
                    predicted_value,
                    expected.get(key) or [],
                    doc_text,
                    rescue=rescue,
                    registry=registry,
                    unknown_type_as=unknown_type_as,
                    field_name=key,
                )
                continue
            # A label the scoring found unscorable (judged on every type the field can be scored
            # as) matches nothing here either, so grounding alone decides; the audit's own type
            # (the field's) could otherwise read it.
            expected_value = None if key in unscorable else expected.get(key)
            audit = audit_scalar_field(
                profile,
                field_type,
                predicted_value,
                expected_value,
                doc_text,
                rescue=rescue,
                registry=registry,
                unknown_type_as=unknown_type_as,
                field_name=key,
            )
            if field_type in CLOSED_TYPES and class_key and not audit["true_items"]:
                folded_predicted = profile.canonical_label(class_key, key, predicted_value) or predicted_value
                folded_expected = profile.canonical_label(class_key, key, expected_value) or expected_value
                if (folded_predicted, folded_expected) != (predicted_value, expected_value):
                    folded = audit_scalar_field(
                        profile,
                        field_type,
                        folded_predicted,
                        folded_expected,
                        doc_text,
                        rescue=rescue,
                        registry=registry,
                        unknown_type_as=unknown_type_as,
                        field_name=key,
                    )
                    if folded["true_items"]:
                        audit = folded
            entity_list_audit[key] = audit

    field_tiers: dict[str, str] | None = None
    if tiers_in is not None:
        marker_field = active.variant.marker.field if active is not None else None
        field_tiers = {}
        for key in field_scores:
            tier = tiers_in.get(key)
            if tier is None and key not in expected and marker_field is not None:
                tier = tiers_in.get(marker_field)
            if tier is None:
                raise MissingTierError(f"scored field {key!r} of class {class_key!r} has no label tier")
            field_tiers[key] = tier

    scores = list(field_scores.values())
    overall = round(compensated_sum(scores) / len(scores), 4) if scores else None
    return ExtractionScoreResult(
        class_key=class_key,
        field_scores=field_scores,
        overall_score=overall,
        ambiguous_fields=ambiguous,
        entity_list_scores=entity_list_scores,
        entity_list_audit=entity_list_audit,
        trace=capture_trace(predicted, profile.trace_capture, correctness=overall),
        similarity_fallbacks=rescue.fallbacks if rescue is not None else (),
        field_type_fallbacks=field_type_fallbacks,
        schema_id=schema.id if schema is not None else None,
        schema_hash=schema.hash if schema is not None else None,
        not_requested_fields=tuple(sorted(not_requested)),
        schema_warnings=tuple(str(w) for w in (getattr(schema, "warnings", ()) or ()))
        if schema is not None
        else (),
        field_tiers=field_tiers,
        unscorable_label_fields=tuple(sorted(unscorable)),
    )
