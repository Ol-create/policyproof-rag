"""In-memory vector search over policy chunks."""
from typing import Callable

import numpy as np

from app.ingest import Chunk

Embedder = Callable[[list[str]], np.ndarray]


def make_embedder(client, model: str) -> Embedder:
    def embed(texts: list[str]) -> np.ndarray:
        resp = client.embeddings.create(model=model, input=texts)
        return np.array([d.embedding for d in resp.data], dtype=np.float32)
    return embed


def _normalise(m: np.ndarray) -> np.ndarray:
    return m / np.maximum(np.linalg.norm(m, axis=1, keepdims=True), 1e-12)


class Retriever:
    def __init__(self, chunks: list[Chunk], embed: Embedder):
        self.chunks = chunks
        self.embed = embed
        self.matrix = _normalise(embed([c.embed_text for c in chunks]))

    def search(self, question: str, k: int) -> list[tuple[Chunk, float]]:
        q = _normalise(self.embed([question]))[0]
        scores = self.matrix @ q  # cosine similarity, since both sides are unit length
        top = np.argsort(-scores)[:k]
        return [(self.chunks[i], float(scores[i])) for i in top]


if __name__ == "__main__":
    import sys

    from openai import OpenAI

    from app.config import EMBED_MODEL, POLICY_DIR, TOP_K
    from app.ingest import load_policies

    r = Retriever(load_policies(POLICY_DIR), make_embedder(OpenAI(), EMBED_MODEL))
    for chunk, score in r.search(sys.argv[1], TOP_K):
        print(f"{score:.3f}  {chunk.doc_id}#{chunk.section}  {chunk.section_title}")
