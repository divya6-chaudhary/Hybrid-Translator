import numpy as np
import requests

OLLAMA_URL = "http://localhost:11434/api/embed"
EMBED_MODEL = "bge-m3"
EMBED_DIM = 1024

def embed(texts, batch_size=16, verbose=False):
    if isinstance(texts, str):
        texts = [texts]
    out = []
    for i in range(0, len(texts), batch_size):
        r = requests.post(
            OLLAMA_URL,
            json={
                "model": EMBED_MODEL,
                "input": texts[i:i + batch_size],
                "keep_alive": "30m",
            },
            timeout=600,
        )
        r.raise_for_status()
        out.extend(r.json()["embeddings"])
        if verbose:
            print(f"  embedded {min(i + batch_size, len(texts))}/{len(texts)}", flush=True)
    return np.asarray(out, dtype=np.float32)