"""Embedding and reranking models, loaded once per process."""
import functools
from concurrent.futures import ThreadPoolExecutor, as_completed

import numpy as np

from . import config


@functools.lru_cache(maxsize=1)
def embedder():
    from sentence_transformers import SentenceTransformer
    m = SentenceTransformer(config.EMBED_MODEL, device=config.DEVICE,
                            model_kwargs={"torch_dtype": "float16"})
    m.max_seq_length = 1024
    return m


@functools.lru_cache(maxsize=1)
def reranker():
    from sentence_transformers import CrossEncoder
    return CrossEncoder(config.RERANK_MODEL, device=config.DEVICE, max_length=1024,
                        model_kwargs={"torch_dtype": "float16"})


def _post(url, body, key=None):
    import requests
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    r = requests.post(url, json=body, headers=headers, timeout=120)
    r.raise_for_status()
    return r.json()


def embed(texts, batch_size=32, on_batch=None) -> np.ndarray:
    """`on_batch(done, total)` reports progress (remote path, batch by batch)."""
    if config.EMBED_URL:
        v = np.asarray(_embed_remote(texts, batch_size, on_batch), dtype=np.float32).reshape(len(texts), -1)
        return v / np.maximum(np.linalg.norm(v, axis=1, keepdims=True), 1e-12)
    v = embedder().encode(texts, batch_size=batch_size, normalize_embeddings=True,
                          convert_to_numpy=True, show_progress_bar=False)
    if on_batch:
        on_batch(len(texts), len(texts))
    return v.astype(np.float32)


def _embed_remote(texts, batch_size, on_batch=None):
    """Vectors for `texts`, in order, from the remote endpoint. The batches are the same runs of
    `batch_size` texts as one after another; up to EMBED_CONCURRENCY of them are in flight at once."""
    batches = [texts[i:i + batch_size] for i in range(0, len(texts), batch_size)]

    def one(batch):
        data = _post(config.EMBED_URL, {"model": config.REMOTE_EMBED_MODEL, "input": batch},
                     config.EMBED_API_KEY)["data"]
        return [d["embedding"] for d in sorted(data, key=lambda d: d["index"])]
    out, done = [None] * len(batches), 0
    with ThreadPoolExecutor(config.EMBED_CONCURRENCY) as pool:
        jobs = {pool.submit(one, b): k for k, b in enumerate(batches)}
        for job in as_completed(jobs):
            k = jobs[job]
            out[k] = job.result()
            done += len(batches[k])
            if on_batch:
                on_batch(done, len(texts))
    return [e for b in out for e in b]


def rerank(query, passages, batch_size=32) -> np.ndarray:
    """Relevance in 0..1 (sigmoid of the cross-encoder logit)."""
    if not passages:
        return np.zeros(0, dtype=np.float32)
    if config.RERANK_URL:
        res = _post(config.RERANK_URL, {"model": config.REMOTE_RERANK_MODEL, "query": query, "documents": passages},
                    config.RERANK_API_KEY)
        s = np.zeros(len(passages), dtype=np.float32)
        for x in res["results"]:
            s[x["index"]] = x["relevance_score"]
        return s
    import torch
    logits = reranker().predict([(query, p) for p in passages], batch_size=batch_size,
                                show_progress_bar=False, activation_fn=torch.nn.Identity())
    return 1 / (1 + np.exp(-np.asarray(logits, dtype=np.float32)))
