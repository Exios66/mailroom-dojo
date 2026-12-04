"""Which fields a document is scored on: its effective extraction schema (gold gate design, section 1).

The labels package owns the schema lineages (a core per class, a derived schema per
subclass, ADR-0010) and publishes each document's **effective schema**
(``mailroom_labels.extraction_schema.EffectiveSchema``). The Dojo reads it through the
structural :class:`ScoringSchema` Protocol below, as it reads labels: it never imports the
labels package, and any object with these attributes works.

When :func:`~mailroom_dojo.field_scoring.score_extraction` is given a schema, a field
outside it is **not requested**: it is listed, never scored, and changes no average. A
field inside it is scored as usual, so a prediction that leaves it out scores 0.0. The
caller passes the schema of the document's *true* class and subclass (from its labels),
never the predicted one, so a misrouted document is scored on what it should have
carried: an error there is a zero, never an unscored row.

:func:`check_scoring_schema` refuses, with a named error, a schema the profile cannot
score: another class, a placeholder selection (contract and merger until the MAUD and
CUAD build replaces them), a field the class does not declare (as a field or as a field
one of its row variants adds), or a field whose schema type differs from the profile's
type for it.

Row variants apply inside the schema only: a field a variant adds, documents as absent or
retypes is scored when the schema requests it, and is not requested otherwise. On the v1
schemas, for example, no ``insurance_claim`` schema requests ``cms_source_table``,
``adjuster`` or ``denial_reasons``, so a CMS DE-SynPUF row scored on its schema is scored on
the five core fields only.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from ..profile.models import ScoringProfile

__all__ = [
    "SELECTED",
    "PlaceholderSchemaError",
    "SchemaField",
    "SchemaMismatchError",
    "ScoringSchema",
    "check_scoring_schema",
]

#: The selection status of a schema the Dojo may score on (``mailroom_labels.extraction_schema``).
SELECTED = "selected"


@runtime_checkable
class SchemaField(Protocol):
    """One field of an effective schema: its name and its Dojo field type."""

    @property
    def name(self) -> str:
        """The field name."""

    @property
    def type(self) -> str:
        """The Dojo field type (``id``, ``date``, ``entity_list:name`` ...)."""


@runtime_checkable
class ScoringSchema(Protocol):
    """A document's effective extraction schema, as the labels package publishes it."""

    @property
    def id(self) -> str:
        """``<class>/<subclass>@v<N>`` or ``<class>/core@v<N>``."""

    @property
    def hash(self) -> str:
        """The canonical hash of the effective field list with types."""

    @property
    def doc_class(self) -> str:
        """The class the schema belongs to."""

    @property
    def selection_status(self) -> str:
        """``selected``, or ``placeholder`` while the class's core waits for another design."""

    @property
    def fields(self) -> Iterable[SchemaField]:
        """The effective fields, in schema order."""


class SchemaMismatchError(ValueError):
    """An effective schema the scoring profile cannot score: another class, an undeclared field, or a field
    whose type differs from the profile's."""


class PlaceholderSchemaError(SchemaMismatchError):
    """A placeholder schema: no score is built on it until its class's core is selected."""


def check_scoring_schema(profile: ScoringProfile, class_key: str, schema: ScoringSchema) -> frozenset[str]:
    """Return the field names ``schema`` requests for ``class_key``, after checking it against the profile.

    Raises :class:`SchemaMismatchError` when the schema names another class, names a field
    the profile's class does not declare, or types a field differently from the profile;
    :class:`PlaceholderSchemaError` when its selection status is not ``selected``; and
    ``KeyError`` for a class the profile lacks.
    """
    spec = profile.require_class(class_key)
    schema_class = str(getattr(schema, "doc_class", "") or "").strip().lower()
    if schema_class != spec.key:
        raise SchemaMismatchError(f"schema {schema.id!r} is for class {schema.doc_class!r}, not {spec.key!r}")
    if schema.selection_status != SELECTED:
        raise PlaceholderSchemaError(
            f"schema {schema.id!r} is {schema.selection_status!r}: no score is built on it until "
            f"its class's core is selected"
        )
    profile_types = {
        added.name: added.field_type for variant in spec.variants for added in variant.added_fields
    }
    profile_types.update(spec.field_types())
    names: list[str] = []
    for schema_field in schema.fields:
        profile_type = profile_types.get(schema_field.name)
        if profile_type is None:
            raise SchemaMismatchError(
                f"schema {schema.id!r} requests {schema_field.name!r}, which class {spec.key!r} "
                f"of profile {profile.client!r} {profile.version!r} does not declare"
            )
        if profile_type != schema_field.type:
            raise SchemaMismatchError(
                f"schema {schema.id!r} types {schema_field.name!r} as {schema_field.type!r}; "
                f"the profile types it {profile_type!r}"
            )
        names.append(schema_field.name)
    return frozenset(names)
