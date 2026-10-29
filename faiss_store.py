"""
Translation Memory vector store (spec section 6.3).

Keeps semantic embeddings in a dedicated FAISS index file, separate from
the SQLite metadata database. SQLite stays the source of truth for
everything structured (source/target text, domain, quality, status);
FAISS is purely a fast nearest-neighbour index keyed by the same integer
`id` used in the translation_units table. This matches the synopsis's
"hybrid storage architecture" (relational DB for metadata, vector DB for
semantic retrieval) at a scale appropriate for a single-machine project.

Cosine similarity is used throughout: embeddings are L2-normalized before
being added or searched, and the index itself is an inner-product index
(IndexFlatIP), so inner product on normalized vectors == cosine similarity.
"""

import os
from pathlib import Path
from typing import List, Sequence, Tuple

import numpy as np
import faiss


class TMVectorStore:
    """FAISS-backed semantic index for translation units.

    Usage:
        store = TMVectorStore("data/tm_index.faiss", dim=384)
        store.add([12, 13], embeddings)   # embeddings: (2, 384) array
        ids, scores = store.search(query_vec, top_k=5)
        store.save()
    """

    def __init__(self, index_path: str, dim: int):
        self.index_path = index_path
        self.dim = dim
        Path(index_path).parent.mkdir(parents=True, exist_ok=True)
        self._index = self._load_or_create()

    # ---------- persistence ----------

    def _load_or_create(self):
        if os.path.exists(self.index_path):
            index = faiss.read_index(self.index_path)
            if index.d != self.dim:
                raise ValueError(
                    f"Existing index at {self.index_path} has dim={index.d}, "
                    f"but this store was opened with dim={self.dim}. "
                    "You changed embedding models — rebuild the index (see rebuild())."
                )
            return index
        # IndexIDMap lets us address vectors by our own TM ids (not just
        # sequential 0..N-1), so we can add/remove without disturbing others.
        base = faiss.IndexFlatIP(self.dim)
        return faiss.IndexIDMap(base)

    def save(self) -> None:
        faiss.write_index(self._index, self.index_path)

    # ---------- helpers ----------

    @staticmethod
    def _normalize(vectors: np.ndarray) -> np.ndarray:
        vectors = np.asarray(vectors, dtype=np.float32)
        if vectors.ndim == 1:
            vectors = vectors.reshape(1, -1)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0  # avoid divide-by-zero on a zero vector
        return vectors / norms

    # ---------- mutation ----------

    def add(self, ids: Sequence[int], vectors: np.ndarray) -> None:
        """Add or replace vectors for the given TM ids. Existing ids are
        removed first so re-adding (e.g. after an edit) doesn't duplicate."""
        ids_arr = np.asarray(ids, dtype=np.int64)
        if len(ids_arr) == 0:
            return
        self.remove(ids_arr)
        vecs = self._normalize(vectors)
        self._index.add_with_ids(vecs, ids_arr)

    def remove(self, ids: Sequence[int]) -> None:
        ids_arr = np.asarray(ids, dtype=np.int64)
        if len(ids_arr) == 0:
            return
        selector = faiss.IDSelectorArray(ids_arr)
        self._index.remove_ids(selector)

    def rebuild(self, ids: Sequence[int], vectors: np.ndarray) -> None:
        """Full rebuild from scratch — use when migrating from the old
        BLOB-in-SQLite storage, or after bulk edits that would be slow to
        remove/re-add one at a time."""
        base = faiss.IndexFlatIP(self.dim)
        self._index = faiss.IndexIDMap(base)
        self.add(ids, vectors)

    
    def clear(self) -> None:
        """Remove all vectors and save an empty FAISS index."""
        base = faiss.IndexFlatIP(self.dim)
        self._index = faiss.IndexIDMap(base)
        self.save()


    # ---------- query ----------

    def search(self, query_vector: np.ndarray, top_k: int = 10) -> Tuple[List[int], List[float]]:
        """Returns (ids, scores) for the top_k nearest TM entries by cosine
        similarity. ids/scores are parallel lists; a FAISS internal -1 id
        (meaning "fewer than top_k vectors in the index") is filtered out."""
        if self._index.ntotal == 0:
            return [], []
        q = self._normalize(query_vector)
        k = min(top_k, self._index.ntotal)
        scores, ids = self._index.search(q, k)
        scores, ids = scores[0], ids[0]
        pairs = [(int(i), float(s)) for i, s in zip(ids, scores) if i != -1]
        return [i for i, _ in pairs], [s for _, s in pairs]

    def __len__(self) -> int:
        return self._index.ntotal