"""Keyword search and organization filters for formal notes."""

from __future__ import annotations

from dataclasses import dataclass
from uuid import UUID

from .notes import FormalNote

_EVIDENCE_MAX_LENGTH = 240


@dataclass(frozen=True)
class KeywordSearchResult:
    note: FormalNote
    query: str
    match_count: int


def normalize_query(query: str | None) -> str | None:
    if query is None:
        return None
    normalized = query.strip()
    return normalized or None


def _sort_by_recency(notes: list[FormalNote]) -> list[FormalNote]:
    """Sort by exact update time, preserving ascending title order for ties."""

    by_title = sorted(notes, key=lambda note: (note.title.casefold(), str(note.id)))
    return sorted(by_title, key=lambda note: note.updated_at, reverse=True)


def search_notes(
    notes: list[FormalNote],
    *,
    query: str | None = None,
    category_id: UUID | None = None,
    tag_ids: list[UUID] | None = None,
) -> list[FormalNote] | list[KeywordSearchResult]:
    normalized_query = normalize_query(query)
    required_tags = set(tag_ids or [])
    filtered = [
        note
        for note in notes
        if (category_id is None or note.category_id == category_id)
        and required_tags.issubset(set(note.tag_ids))
    ]

    if normalized_query is None:
        return _sort_by_recency(filtered)

    folded_query = normalized_query.casefold()
    matches = [
        KeywordSearchResult(note, normalized_query, note.body.casefold().count(folded_query))
        for note in filtered
    ]
    return sorted(
        (match for match in matches if match.match_count > 0),
        key=lambda match: (
            -match.match_count,
            match.note.title.casefold(),
            str(match.note.id),
        ),
    )


def evidence_snippet(note: FormalNote, query: str) -> str:
    if len(note.body) <= _EVIDENCE_MAX_LENGTH:
        return note.body

    start = max(0, note.body.casefold().find(query.casefold()) - 80)
    end = min(len(note.body), start + _EVIDENCE_MAX_LENGTH)
    snippet = note.body[start:end]
    if start > 0:
        snippet = "…" + snippet
    if end < len(note.body):
        snippet += "…"
    return snippet
