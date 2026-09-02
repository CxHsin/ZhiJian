"""Keyword search and organization filters for formal notes."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal
from uuid import UUID

from .indexing import SemanticChunk
from .notes import FormalNote

_EVIDENCE_MAX_LENGTH = 240
_SEMANTIC_EVIDENCE_THRESHOLD = 0.5
SearchSource = Literal["keyword", "semantic", "hybrid"]
SearchMode = Literal["browse", "keyword", "semantic", "hybrid"]


@dataclass(frozen=True)
class KeywordSearchResult:
    note: FormalNote
    query: str
    match_count: int


@dataclass(frozen=True)
class NoteSearchResult:
    """A public-safe search result with modality details but no raw scores."""

    note: FormalNote
    query: str
    source: SearchSource
    keyword_match_count: int = 0
    semantic_evidence: str | None = None
    _fused_score: float = 0.0


@dataclass(frozen=True)
class SearchOutcome:
    results: list[NoteSearchResult]
    mode: SearchMode
    degraded: bool
    incomplete: bool
    reason: str | None = None

    @property
    def message(self) -> str | None:
        messages = {
            "semantic_index_pending": "语义索引尚未就绪，已降级为关键词检索，结果可能不完整",
            "semantic_index_failed": "语义索引生成失败，已降级为关键词检索，结果可能不完整",
            "semantic_index_invalid": "语义索引需要重建，已降级为关键词检索，结果可能不完整",
            "semantic_index_unavailable": "语义索引不可用，已降级为关键词检索，结果可能不完整",
            "embedding_not_configured": "Embedding 未配置，已降级为关键词检索，结果可能不完整",
            "embedding_unavailable": "Embedding 服务不可用，已降级为关键词检索，结果可能不完整",
            "network_timeout": "Embedding 服务超时，已降级为关键词检索，结果可能不完整",
            "connection": "Embedding 服务连接失败，已降级为关键词检索，结果可能不完整",
            "authentication": "Embedding 服务认证失败，已降级为关键词检索，结果可能不完整",
            "quota": "Embedding 服务额度不足，已降级为关键词检索，结果可能不完整",
            "dimension_mismatch": "Embedding 向量维度不一致，已降级为关键词检索，结果可能不完整",
            "incompatible_response": "Embedding 返回格式无效，已降级为关键词检索，结果可能不完整",
        }
        return messages.get(self.reason) if self.reason is not None else None


def normalize_query(query: str | None) -> str | None:
    if query is None:
        return None
    normalized = query.strip()
    return normalized or None


def _filtered_notes(
    notes: list[FormalNote],
    *,
    category_id: UUID | None,
    tag_ids: list[UUID] | None,
) -> list[FormalNote]:
    required_tags = set(tag_ids or [])
    return [
        note
        for note in notes
        if (category_id is None or note.category_id == category_id)
        and required_tags.issubset(set(note.tag_ids))
    ]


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
    filtered = _filtered_notes(notes, category_id=category_id, tag_ids=tag_ids)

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


def _normalize_scores(scores: dict[UUID, float]) -> dict[UUID, float]:
    if not scores:
        return {}
    minimum = min(scores.values())
    maximum = max(scores.values())
    if math.isclose(minimum, maximum):
        return {note_id: 1.0 for note_id in scores}
    span = maximum - minimum
    return {note_id: (score - minimum) / span for note_id, score in scores.items()}


def _cosine_similarity(
    left: Sequence[float], right: Sequence[float]
) -> float | None:
    if len(left) == 0 or len(left) != len(right):
        return None
    if any(
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(float(value))
        for value in (*left, *right)
    ):
        return None
    dot = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    left_norm = math.sqrt(sum(float(value) ** 2 for value in left))
    right_norm = math.sqrt(sum(float(value) ** 2 for value in right))
    if math.isclose(left_norm, 0.0) or math.isclose(right_norm, 0.0):
        return None
    return dot / (left_norm * right_norm)


def _shorten_evidence(text: str) -> str:
    if len(text) <= _EVIDENCE_MAX_LENGTH:
        return text
    return text[:_EVIDENCE_MAX_LENGTH] + "…"


def hybrid_search_notes(
    notes: list[FormalNote],
    chunks: list[SemanticChunk],
    *,
    query: str,
    query_vector: Sequence[float] | None,
    category_id: UUID | None = None,
    tag_ids: list[UUID] | None = None,
    incomplete: bool = False,
    reason: str | None = None,
) -> SearchOutcome:
    """Search owned, already-filtered note content with safe hybrid ranking.

    Keyword and semantic scores are normalized independently before the initial
    50/50 fusion. Raw scores stay internal; callers receive only source and
    evidence explanations.
    """

    normalized_query = normalize_query(query)
    if normalized_query is None:
        raise ValueError("hybrid search requires a non-empty query")
    filtered = _filtered_notes(notes, category_id=category_id, tag_ids=tag_ids)
    notes_by_id = {note.id: note for note in filtered}
    folded_query = normalized_query.casefold()
    keyword_counts = {
        note.id: note.body.casefold().count(folded_query)
        for note in filtered
        if note.body.casefold().count(folded_query) > 0
    }

    semantic_matches: dict[UUID, tuple[float, str]] = {}
    semantic_chunk_available = query_vector is not None and bool(chunks)
    if query_vector is not None:
        for chunk in chunks:
            note = notes_by_id.get(chunk.note_id)
            if (
                note is None
                or chunk.owner_id != note.owner_id
                or chunk.content_version != note.content_version
            ):
                continue
            similarity = _cosine_similarity(query_vector, chunk.embedding)
            if similarity is None or similarity < _SEMANTIC_EVIDENCE_THRESHOLD:
                continue
            current = semantic_matches.get(note.id)
            if current is None or similarity > current[0]:
                semantic_matches[note.id] = (similarity, _shorten_evidence(chunk.text))

    keyword_scores = _normalize_scores(
        {note_id: float(count) for note_id, count in keyword_counts.items()}
    )
    semantic_scores = _normalize_scores(
        {note_id: match[0] for note_id, match in semantic_matches.items()}
    )
    semantic_available = semantic_chunk_available and bool(semantic_matches)
    keyword_available = bool(keyword_counts)
    candidate_ids = set(keyword_counts) | set(semantic_matches)

    if semantic_available and keyword_available:
        mode: SearchMode = "hybrid"
    elif semantic_available:
        mode = "semantic"
    else:
        mode = "keyword"

    results: list[NoteSearchResult] = []
    for note_id in candidate_ids:
        note = notes_by_id[note_id]
        has_keyword = note_id in keyword_scores
        has_semantic = note_id in semantic_scores
        if semantic_available and keyword_available:
            fused_score = 0.5 * keyword_scores.get(note_id, 0.0) + 0.5 * semantic_scores.get(
                note_id, 0.0
            )
        elif semantic_available:
            fused_score = semantic_scores.get(note_id, 0.0)
        else:
            fused_score = keyword_scores.get(note_id, 0.0)
        source: SearchSource = (
            "hybrid" if has_keyword and has_semantic else "semantic" if has_semantic else "keyword"
        )
        results.append(
            NoteSearchResult(
                note=note,
                query=normalized_query,
                source=source,
                keyword_match_count=keyword_counts.get(note_id, 0),
                semantic_evidence=(
                    semantic_matches[note_id][1] if has_semantic else None
                ),
                _fused_score=fused_score,
            )
        )

    results.sort(
        key=lambda result: (
            -result._fused_score,
            result.note.title.casefold(),
            str(result.note.id),
        )
    )
    return SearchOutcome(
        results=results,
        mode=mode,
        degraded=(incomplete or reason is not None),
        incomplete=incomplete,
        reason=reason,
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
