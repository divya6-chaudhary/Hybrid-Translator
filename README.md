# Translation Memory + LLM Hybrid Translator

A working Python system that combines a **Translation Memory (TM)** with a **locally hosted Large Language Model (LLM)** for English ↔ Hindi translation. Approved translations are reused directly, close matches are retrieved to guide the LLM, and new human-approved translations grow the memory over time.

## Features

- SQLite Translation Memory (`translation_units`, 67,443 entries)
- Exact matching (approved exact matches returned without calling the LLM)
- Fuzzy lexical matching with RapidFuzz
- Multilingual semantic retrieval using **bge-m3** (1024-dim) embeddings served through Ollama
- NumPy cosine-similarity vector store (no FAISS dependency)
- Weighted hybrid ranking of exact, lexical and semantic scores
- Terminology constraints injected into the prompt
- Local LLM translation using **aya-expanse:8b** via Ollama
- Regex-based protection of numbers and entities
- Number and terminology validation of the output
- FastAPI backend, web frontend, command-line interface and optional Streamlit app
- Human approval step that adds verified translations back to the TM
- Evaluation script (`quality.py`) with sacreBLEU, chrF++, TER, BERTScore, COMET, COMETKiwi and an LLM-based MQM check

## How it works

```text
Source sentence
      │
      ▼
 Exact match? ──yes──► Return approved TM translation
      │ no
      ▼
 Fuzzy (RapidFuzz) + Semantic (bge-m3 + NumPy store) retrieval
      │
      ▼
 Weighted hybrid ranking → top TM matches + terminology
      │
      ▼
 Prompt → aya-expanse:8b (Ollama)
      │
      ▼
 Number / terminology validation
      │
      ▼
 Human review → approve → added to TM and vector store
```

## Project structure

```text
.
├── backend.py          # FastAPI application
├── cli.py              # Command-line interface
├── app.py              # Optional Streamlit interface
├── config.py           # Models, paths, weights and thresholds
├── embeddings.py       # bge-m3 embeddings through Ollama
├── faiss_store.py      # TMVectorStore: NumPy cosine vector store
├── quality.py          # Evaluation metrics
├── requirements.txt
├── data/
│   └── tm_index.npz    # Saved vector index
└── frontend/           # Web frontend (npm)
```

## Requirements

- Python 3.12
- Node.js and npm (for the frontend)
- [Ollama](https://ollama.com) installed and running
- Enough RAM/VRAM to run an 8B model locally

## Setup

### 1. Create and activate a virtual environment

Windows (PowerShell):

```powershell
python -m venv venv312
.\venv312\Scripts\Activate.ps1
```

Linux / macOS:

```bash
python3 -m venv venv312
source venv312/bin/activate
```

### 2. Install Python packages

```bash
pip install -r requirements.txt
```

### 3. Pull the Ollama models

```bash
ollama pull aya-expanse:8b
ollama pull bge-m3
```

### 4. Install frontend dependencies

```bash
cd frontend
npm install
cd ..
```

## Running the project

### Backend

```bash
python -m uvicorn backend:app --reload --port 8000
```

### Frontend

In a second terminal:

```bash
cd frontend
npm run dev
```

### Command-line interface

```bash
python cli.py \
  --text "The application should be submitted online before the deadline." \
  --source-language English \
  --target-language Hindi \
  --domain administration
```

Add `--force-llm` to skip the exact-match shortcut and always generate a new translation.


Select **Force LLM generation** to bypass exact matches.

## Configuration

All settings live in `config.py`, including the LLM name, embedding model, database and index paths, ranking weights and similarity thresholds. To use a different Ollama model, change the model name there and pull it first:

```bash
ollama pull <model-name>
```

## Exact-match behaviour

Approved exact matches are returned directly without calling the LLM. Use `--force-llm` (CLI) or **Force LLM generation** (Streamlit) to generate a fresh translation instead.

## Evaluation

`quality.py` scores translations sentence by sentence with:

- sacreBLEU: BLEU, chrF++ (word_order=2) and TER
- BERTScore
- COMET (`Unbabel/wmt22-comet-da`) and COMETKiwi
- LLM-MQM check using aya-expanse via Ollama (temperature 0)

```bash
python quality.py
```

## Notes

- The system runs fully offline once the Ollama models are pulled.
- Entity protection is regex-based; spaCy NER is not used.
- The vector store is a plain NumPy cosine-similarity index saved to `data/tm_index.npz`, so no native FAISS or PyTorch DLLs are needed for retrieval. This works on systems where unsigned DLLs are blocked.
- Rebuild the vector index after bulk-importing new entries into the TM.