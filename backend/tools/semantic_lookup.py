"""Semantic embedding lookup via Google Gemini Embedding 2 (`google-genai` SDK).

Uses `GEMINI_API_KEY` (no GPU required). Never imports backend.harness.*.
"""
from __future__ import annotations

import os
from typing import Any, Dict, List, Optional, Sequence


def embed_texts(
    texts: Sequence[str],
    *,
    model: str = "gemini-embedding-2",
    output_dimensionality: int = 768,
    api_key: Optional[str] = None,
) -> List[List[float]]:
    """Return unit-normalized embedding vectors for a sequence of texts."""
    key = api_key or os.getenv("GEMINI_API_KEY")
    if not key:
        raise RuntimeError("Missing GEMINI_API_KEY for Gemini Embedding 2.")
    from google import genai  # type: ignore
    from google.genai import types  # type: ignore

    client = genai.Client(api_key=key)
    resp = client.models.embed_content(
        model=model,
        contents=list(texts),
        config=types.EmbedContentConfig(output_dimensionality=output_dimensionality),
    )
    return [list(emb.values) for emb in (resp.embeddings or [])]


def semantic_best_match(
    query: str,
    candidates: Sequence[str],
    *,
    min_score: float = 0.65,
    output_dimensionality: int = 768,
) -> Optional[Dict[str, Any]]:
    """Find the closest semantic candidate using unit-normalized dot product."""
    clean_candidates = [str(c).strip() for c in candidates if str(c).strip()]
    if not query.strip() or not clean_candidates:
        return None
    formatted = [f"task: search result | query: {query.strip()}"] + [
        f"title: {c} | text: {c}" for c in clean_candidates
    ]
    vectors = embed_texts(formatted, output_dimensionality=output_dimensionality)
    if len(vectors) != len(formatted):
        return None
    q_vec, doc_vecs = vectors[0], vectors[1:]
    best_idx = -1
    best_score = -1.0
    for idx, d_vec in enumerate(doc_vecs):
        score = sum(a * b for a, b in zip(q_vec, d_vec))
        if score > best_score:
            best_score = score
            best_idx = idx
    if best_idx >= 0 and best_score >= min_score:
        return {"match": clean_candidates[best_idx], "score": round(best_score, 4), "index": best_idx}
    return None
