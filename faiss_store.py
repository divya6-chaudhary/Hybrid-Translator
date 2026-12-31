"""
Translation Memory vector store (spec section 6.3).

NumPy-backed semantic index, keyed by the integer `id` in the
translation_units table. SQLite stays the source of truth for metadata.

Cosine similarity: embeddings are L2-normalized on add and search, so the
dot product equals cosine similarity (same math as FAISS IndexFlatIP).
Pure NumPy, so no native vector-DB binary is needed.
"""

import os
from pathlib import Path
from typing import List, Sequence, Tuple

import numpy as np


class TMVectorStore:
    """Usage:
        store = TMVectorStore("data/tm_index.npz", dim=1024)
        store.add([12, 13], embeddings)   # embeddings: (2, 1024) array
        ids, scores = store.search(query_vec, top_k=5)
        store.save()
    """

    def __init__(self, index_path: str, dim: int):
        self.index_path = index_path
        self.dim = dim
        Path(index_path).parent.mkdir(parents=True, exist_ok=True)
        self._ids = np.empty(0, dtype=np.int64)
        self._vecs = np.empty((0, dim), dtype=np.float32)
        self._load()

    # ---------- persistence ----------

    def _load(self) -> None:
        if not os.path.exists(self.index_path):
            return
        with np.load(self.index_path) as data:
            ids, vecs = data["ids"], data["vecs"]
        if vecs.ndim != 2 or vecs.shape[1] != self.dim:
            raise ValueError(
                f"Existing index at {self.index_path} has dim={vecs.shape[-1]}, "
                f"but this store was opened with dim={self.dim}. "
                "You changed embedding models — rebuild the index (see rebuild())."
            )
        self._ids = ids.astype(np.int64)
        self._vecs = vecs.astype(np.float32)

    def save(self) -> None:
        # Write to a temp file, then swap, so a crash can't corrupt the index.
        tmp = self.index_path + ".tmp"
        with open(tmp, "wb") as f:
            np.savez(f, ids=self._ids, vecs=self._vecs)
        os.replace(tmp, self.index_path)

    # ---------- helpers ----------

    @staticmethod
    def _normalize(vectors: np.ndarray) -> np.ndarray:
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim == 1:
            vectors = vectors.reshape(1, -1)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return vectors / norms

    # ---------- mutation ----------

    def add(self, ids: Sequence[int], vectors: np.ndarray) -> None:
        """Add or replace vectors for the given TM ids."""
        ids_arr = np.asarray(ids, dtype=np.int64)
        if len(ids_arr) == 0:
            return
        vecs = self._normalize(vectors)
        if vecs.shape[0] != len(ids_arr) or vecs.shape[1] != self.dim:
            raise ValueError(
                f"Expected ({len(ids_arr)}, {self.dim}) vectors, got {vecs.shape}"
            )
        self.remove(ids_arr)
        self._ids = np.concatenate([self._ids, ids_arr])
        self._vecs = np.vstack([self._vecs, vecs])

    def remove(self, ids: Sequence[int]) -> None:
        ids_arr = np.asarray(ids, dtype=np.int64)
        if len(ids_arr) == 0 or len(self._ids) == 0:
            return
        keep = ~np.isin(self._ids, ids_arr)
        self._ids = self._ids[keep]
        self._vecs = self._vecs[keep]

    def rebuild(self, ids: Sequence[int], vectors: np.ndarray) -> None:
        """Full rebuild from scratch."""
        self._ids = np.empty(0, dtype=np.int64)
        self._vecs = np.empty((0, self.dim), dtype=np.float32)
        self.add(ids, vectors)

    def clear(self) -> None:
        """Remove all vectors and save an empty index."""
        self._ids = np.empty(0, dtype=np.int64)
        self._vecs = np.empty((0, self.dim), dtype=np.float32)
        self.save()

    # ---------- query ----------

    def search(self, query_vector: np.ndarray, top_k: int = 10) -> Tuple[List[int], List[float]]:
        """Returns (ids, scores) for the top_k nearest TM entries by cosine
        similarity, best first."""
        n = len(self._ids)
        if n == 0:
            return [], []
        q = self._normalize(query_vector)[0]
        scores = self._vecs @ q
        k = min(top_k, n)
        if k < n:
            top = np.argpartition(-scores, k - 1)[:k]
        else:
            top = np.arange(n)
        top = top[np.argsort(-scores[top])]
        return [int(self._ids[i]) for i in top], [float(scores[i]) for i in top]

    def __len__(self) -> int:
        return len(self._ids)