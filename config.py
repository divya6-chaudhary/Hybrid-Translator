from dataclasses import dataclass

@dataclass
class Settings:
    db_path: str = "data/translation_memory.db"
    faiss_index_path: str = "data/tm_index.faiss"
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
    llm_model: str = "aya-expanse:8b"
    top_k: int = 5
    min_relevance_score: float = 0.45
    exact_weight: float = 0.20
    fuzzy_weight: float = 0.25
    semantic_weight: float = 0.40
    domain_weight: float = 0.10
    quality_weight: float = 0.05
    max_new_tokens: int = 256
    temperature: float = 0.1

SETTINGS = Settings()
