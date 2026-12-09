"""Element scorers that ship with the Dojo, each for one field type; a profile enables them by name.

``cms_doc_ref`` scores CMS supporting-document identifiers; ``ratio`` and
``matching_right_period_ordinal`` score the merger fields built from MAUD (build plan Task 2).
"""

from types import MappingProxyType

from .cms_identifiers import CMS_DOC_REF_TYPE, score_cms_doc_ref
from .ordinal import (
    MATCHING_RIGHT_PERIOD_CREDITS,
    MATCHING_RIGHT_PERIOD_EXACT_TERMS,
    MATCHING_RIGHT_PERIOD_SCALE,
    MATCHING_RIGHT_PERIOD_TYPE,
    make_ordinal_scorer,
)
from .ratio import RATIO_TYPE, score_ratio

__all__ = ["BUNDLED_PLUGINS", "make_ordinal_scorer", "score_cms_doc_ref", "score_ratio"]

#: Plug-in field types a profile may name in ``scorer_plugins`` without supplying code.
BUNDLED_PLUGINS = MappingProxyType(
    {
        CMS_DOC_REF_TYPE: score_cms_doc_ref,
        RATIO_TYPE: score_ratio,
        MATCHING_RIGHT_PERIOD_TYPE: make_ordinal_scorer(
            MATCHING_RIGHT_PERIOD_SCALE, MATCHING_RIGHT_PERIOD_EXACT_TERMS, MATCHING_RIGHT_PERIOD_CREDITS
        ),
    }
)
