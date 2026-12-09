"""Document text sources for grounding pairs.

A pair record never carries document text; it names a `source` and a `doc_id`, and a
DocumentSource resolves the text at run time. A new corpus (for example generated insurance
claims and correspondence from another repository) adds a source class, not a new pair format.
"""

from __future__ import annotations

import glob
import hashlib
from typing import Protocol


class DocumentSource(Protocol):
    name: str

    def text(self, doc_id: str) -> str | None: ...


class MailroomParquetSource:
    """Text of mailroom-dataset documents from the pinned Hub revision's `default` parquet shards.

    Each document's text is checked against the Hub's own content_sha256 when present.
    """

    def __init__(
        self,
        parquet_dir: str,
        revision: str,
        hub_index: str | None = None,
        text_column: str = "doc_text",
        doc_ids: set[str] | None = None,
    ):
        """hub_index: the repository's labels/hub-<rev>/documents.jsonl. The `default` parquet carries no
        document id, so each row is keyed by sha256(doc_text) and mapped to every document_id whose
        content_sha256 matches (the content hash is the join key and the integrity check at once).

        doc_ids (needs hub_index): load only these documents. Rows are filtered by the index's filename
        before any text is taken into Python, so a document outside the asked splits (held-out included)
        is never hashed or kept; `missing` lists the asked ids that got no text."""
        import json

        import pyarrow.parquet as pq

        self.name = f"mailroom-dataset@{revision[:8]}"
        self._texts: dict[str, str] = {}
        self.unverified: list[str] = []
        ids_by_sha: dict[str, list[str]] = {}
        filters = None
        if doc_ids is not None and not hub_index:
            raise ValueError("doc_ids needs hub_index: the index maps each id to its filename")
        if hub_index:
            with open(hub_index, encoding="utf-8") as fh:
                rows = [json.loads(line) for line in fh]
            if doc_ids is not None:
                rows = [r for r in rows if r["document_id"] in doc_ids]
                filters = [("filename", "in", sorted({r["filename"] for r in rows}) or [""])]
            for r in rows:
                ids_by_sha.setdefault(r["content_sha256"], []).append(r["document_id"])
        for path in sorted(glob.glob(f"{parquet_dir}/**/*.parquet", recursive=True)):
            table = pq.read_table(path, columns=[text_column, "filename"], filters=filters)
            for row in table.to_pylist():
                text = row.get(text_column)
                if text is None:
                    continue
                sha = hashlib.sha256(text.encode()).hexdigest()
                ids = ids_by_sha.get(sha)
                if not ids:
                    self.unverified.append(row["filename"])
                    continue
                for doc_id in ids:
                    self._texts[doc_id] = text
        self.missing = sorted(set(doc_ids) - set(self._texts)) if doc_ids is not None else []

    def text(self, doc_id):
        return self._texts.get(doc_id)


class InMemorySource:
    """Synthetic or test documents: {doc_id: text}."""

    def __init__(self, name: str, texts: dict[str, str]):
        self.name, self._texts = name, dict(texts)

    def text(self, doc_id):
        return self._texts.get(doc_id)
