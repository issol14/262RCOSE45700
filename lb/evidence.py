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
