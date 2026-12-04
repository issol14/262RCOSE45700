"""Recover additional document evidence when initial retrieval is inconclusive."""

import asyncio
from itertools import zip_longest

from . import config, generate, index, retrieve


def _key(passage):
    return passage["doc_id"], passage["chunk"]["id"]


def _merge(original, rewritten, limit):
    """Keep both rankings represented without repeating a source chunk."""
    ranked = {}
    for pair in zip_longest(original, rewritten):
        for passage in pair:
            if passage is not None:
                ranked.setdefault(_key(passage), passage)
                if len(ranked) >= limit:
                    return list(ranked.values())
    return list(ranked.values())


def expand(passages):
    """Append neighboring chunks in evidence order, within a bounded context."""
    limit = config.TOP_CONTEXT * 2
    candidates = {_key(passage): passage for passage in passages[:limit]}
    positions = {}
    for passage in passages:
        if len(candidates) >= limit:
            break
        doc_id, chunk_id = _key(passage)
        if doc_id not in positions:
            chunks = index.load(doc_id).chunks
            positions[doc_id] = chunks, {chunk["id"]: i for i, chunk in enumerate(chunks)}
        chunks, by_id = positions[doc_id]
        i = by_id.get(chunk_id)
        if i is None:
            continue
        for neighbor in chunks[max(0, i - 1):i + 2]:
            if abs(neighbor["page"] - passage["chunk"]["page"]) > 1:
                continue
            source = {"doc_id": doc_id, "chunk": neighbor, "rerank": None}
            candidates.setdefault(_key(source), source)
            if len(candidates) >= limit:
                break
    return list(candidates.values())


async def recover(doc_ids, question, passages, mode="hybrid_rerank", model=None):
    """Try a focused rewrite, then gather the original and nearby sources.

    Rewriting affects discovery. The original question still defines what the
    reranker should consider relevant, and the returned sources retain their
    original chunk IDs and page coordinates.
    """
    if not doc_ids:
        return []
    query = (await generate.rewrite(question, model=model)).strip()
    rewritten = []
    if query and query != question.strip() and not generate.is_abstain(query):
        if len(doc_ids) == 1:
            doc_id = doc_ids[0]
            results = await asyncio.to_thread(retrieve.retrieve, doc_id, query, mode, rerank_query=question)
            rewritten = [{**source, "doc_id": doc_id} for source in results]
        else:
            rewritten = await asyncio.to_thread(retrieve.retrieve_many, doc_ids, query, rerank_query=question)
    ranked = _merge(passages, rewritten, config.TOP_CONTEXT)
    return await asyncio.to_thread(expand, ranked)
