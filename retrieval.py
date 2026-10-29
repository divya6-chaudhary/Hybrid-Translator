from dataclasses import dataclass, asdict
from typing import List, Dict, Optional
import math

import numpy as np
from rapidfuzz.fuzz import ratio

from faiss_store import TMVectorStore


@dataclass
class Match:
    """A Translation Memory candidate and its retrieval/ranking signals."""

    id: int
    source_text: str
    target_text: str
    domain: str
    quality_score: float
    exact_score: float
    fuzzy_score: float
    semantic_score: float
    domain_score: float
    final_score: float
    match_type: str
    sub_domain: Optional[str] = None
    status: Optional[str] = None
    # Fuzzy + semantic similarity only (reweighted to 0..1). Used by the
    # decision controller (spec section 14). final_score is unchanged.
    content_score: float = 0.0
    # Section 15: "trusted", "advisory" (lower quality) or "untrusted".
    trust: str = "trusted"

    def to_dict(self) -> dict:
        """Return a JSON-friendly dictionary representation of this match."""
        return asdict(self)


REQUIRED_WEIGHT_KEYS = {"exact", "fuzzy", "semantic", "domain", "quality"}

# Search broadly in FAISS, then use the scores for the records supplied to
# retrieve(). The records list is expected to have already been filtered for
# the appropriate language pair and any other database-level constraints.
#
# Note: if the FAISS index is much larger than this breadth, a record outside
# the nearest 200 indexed vectors receives semantic_score=0.0 in this pass.
# Increase this value if testing shows relevant filtered records are being
# missed. Changing this value does not change the final-score threshold.
SEMANTIC_SEARCH_BREADTH = 200

# Section 15: trusted vs untrusted TM entries.
TM_TRUSTED_QUALITY = 0.80   # at or above: trusted
TM_MIN_QUALITY = 0.50       # below: untrusted (never given to the LLM)


def _trust_level(status, quality: float) -> str:
    if str(status or "approved").strip().casefold() != "approved":
        return "untrusted"
    if quality < TM_MIN_QUALITY:
        return "untrusted"
    if quality < TM_TRUSTED_QUALITY:
        return "advisory"
    return "trusted"


class HybridRetriever:
    def __init__(
        self,
        model_name: str,
        weights: Dict[str, float],
        vector_store: TMVectorStore,
    ):
        missing = REQUIRED_WEIGHT_KEYS - weights.keys()
        if missing:
            raise ValueError(f"weights missing required keys: {missing}")

        # Copy and validate the weights so later caller-side mutations cannot
        # silently alter the ranking behavior.
        self.weights = {key: float(weights[key]) for key in REQUIRED_WEIGHT_KEYS}

        if any(not math.isfinite(value) or value < 0.0
               for value in self.weights.values()):
            raise ValueError("weights must be finite, non-negative numbers")

        total = sum(self.weights.values())
        if not (0.99 <= total <= 1.01):
            raise ValueError(f"weights must sum to 1.0, got {total:.3f}")

        # Lazy import: sentence-transformers (and torch) are only imported
        # when a retriever is constructed.
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(
            model_name,
            device="cpu",
        )
        self.vector_store = vector_store

    @staticmethod
    def normalize(text: str) -> str:
        """
        Normalize text for exact/fuzzy comparison.

        Case-folding handles uppercase/lowercase differences, and split/join
        collapses repeated whitespace. Punctuation is intentionally preserved
        so sentences with different punctuation are not automatically treated
        as identical.
        """
        if text is None:
            return ""
        return " ".join(str(text).strip().casefold().split())

    def embed(
        self,
        texts: List[str],
        show_progress: bool = False,
    ) -> np.ndarray:
        """
        Encode text with normalized embeddings.

        Exposed for TM-update/index-rebuild paths so callers can reuse the
        same embedding model without loading a second model instance.
        """
        if not texts:
            return np.empty((0, 0), dtype=np.float32)

        return self.model.encode(
            texts,
            normalize_embeddings=True,
            batch_size=64,
            show_progress_bar=show_progress,
        )

    @staticmethod
    def classify_match(
        exact: float,
        fuzzy: float,
        semantic: float,
    ) -> str:
        """
        Classify a candidate by its strongest meaningful retrieval signal.

        Exact/fuzzy bands follow the project plan:
          Exact:          normalized source text is identical
          High Fuzzy:     fuzzy >= 0.85
          Medium Fuzzy:   fuzzy >= 0.70
          Low Fuzzy:      fuzzy >= 0.50
          Semantic Only:  low lexical overlap but semantic >= 0.45
          No Reliable Match: otherwise
        """
        if exact >= 1.0:
            return "Exact"

        if fuzzy >= 0.85:
            return "High Fuzzy"

        if fuzzy >= 0.70:
            return "Medium Fuzzy"

        if fuzzy >= 0.50:
            return "Low Fuzzy"

        if semantic >= 0.45:
            return "Semantic Only"

        return "No Reliable Match"

    def retrieve(
        self,
        query: str,
        records: List[dict],
        domain: str,
        top_k: int = 5,
        min_score: float = 0.45,
    ) -> List[Match]:
        """
        Retrieve and rank TM candidates.

        `min_score` is a cutoff on the *combined final relevance score*.
        It is distinct from the project's TM_MIN_RELEVANCE setting (0.70),
        which may be applied by the caller when deciding whether to reuse a
        TM translation directly. Keeping this default at 0.45 preserves the
        existing candidate-retrieval behavior.

        `records` should contain the already language/domain-filtered SQLite
        records. The method returns up to `top_k` candidates, highest score
        first.
        """
        if not records or top_k <= 0:
            return []

        if not math.isfinite(float(min_score)):
            raise ValueError("min_score must be a finite number")

        q_norm = self.normalize(query)
        if not q_norm:
            return []

        q_emb = self.embed([query])[0]

        # Semantic scores are keyed by the same SQLite record ID used in the
        # vector store. Keep this lookup so records not found in the returned
        # FAISS neighbourhood receive a semantic score of 0.0.
        try:
            index_size = len(self.vector_store)
        except (TypeError, AttributeError):
            index_size = 0

        breadth = min(SEMANTIC_SEARCH_BREADTH, index_size)
        if breadth > 0:
            found_ids, found_scores = self.vector_store.search(
                q_emb,
                top_k=breadth,
            )
            semantic_by_id = {
                int(record_id): float(score)
                for record_id, score in zip(found_ids, found_scores)
            }
        else:
            semantic_by_id = {}

        query_domain_normalized = (
            str(domain).strip().casefold() if domain is not None else ""
        )

        matches: List[Match] = []

        for rec in records:
            # Missing or invalid IDs cannot be matched safely to FAISS.
            try:
                record_id = int(rec["id"])
            except (KeyError, TypeError, ValueError):
                continue

            source_text = str(rec.get("source_text") or "")
            target_text = str(rec.get("target_text") or "")
            src_norm = self.normalize(source_text)

            sem = float(semantic_by_id.get(record_id, 0.0))
            if not math.isfinite(sem):
                sem = 0.0
            sem = max(0.0, min(1.0, sem))

            exact = 1.0 if src_norm == q_norm else 0.0
            fuzzy = ratio(q_norm, src_norm) / 100.0 if src_norm else 0.0

            rec_domain_value = rec.get("domain")
            rec_domain = (
                str(rec_domain_value).strip()
                if rec_domain_value is not None
                else ""
            )
            rec_domain_normalized = rec_domain.casefold()

            if not rec_domain_normalized:
                domain_score = 0.0
            elif rec_domain_normalized == query_domain_normalized:
                domain_score = 1.0
            elif rec_domain_normalized == "general":
                domain_score = 0.5
            else:
                domain_score = 0.0

            try:
                quality = float(rec.get("quality_score", 1.0))
            except (TypeError, ValueError):
                quality = 1.0

            if not math.isfinite(quality):
                quality = 1.0
            quality = max(0.0, min(1.0, quality))

            final = (
                self.weights["exact"] * exact
                + self.weights["fuzzy"] * fuzzy
                + self.weights["semantic"] * sem
                + self.weights["domain"] * domain_score
                + self.weights["quality"] * quality
            )

            match_type = self.classify_match(
                exact=exact,
                fuzzy=fuzzy,
                semantic=sem,
            )

            # Content-only similarity (fuzzy + semantic, reweighted).
            w_f, w_s = self.weights["fuzzy"], self.weights["semantic"]
            if exact >= 1.0:
                content = 1.0
            elif (w_f + w_s) > 0:
                content = (w_f * fuzzy + w_s * sem) / (w_f + w_s)
            else:
                content = max(fuzzy, sem)

            matches.append(
                Match(
                    id=record_id,
                    source_text=source_text,
                    target_text=target_text,
                    domain=rec_domain,
                    quality_score=quality,
                    exact_score=exact,
                    fuzzy_score=fuzzy,
                    semantic_score=sem,
                    domain_score=domain_score,
                    final_score=float(final),
                    match_type=match_type,
                    sub_domain=rec.get("sub_domain"),
                    status=rec.get("status"),
                    content_score=float(content),
                    trust=_trust_level(rec.get("status"), quality),
                )
            )

        # Sort deterministically: final combined score first, then exact
        # match, fuzzy similarity, and semantic similarity as tie-breakers.
        matches.sort(
            key=lambda match: (
                match.final_score,
                match.exact_score,
                match.fuzzy_score,
                match.semantic_score,
            ),
            reverse=True,
        )

        matches = [match for match in matches if match.final_score >= min_score]
        return matches[:top_k]