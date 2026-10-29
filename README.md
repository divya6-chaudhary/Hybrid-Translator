# Translation Memory + LLM Hybrid Translator

A working Python MVP combining:

- SQLite Translation Memory
- exact matching
- RapidFuzz lexical matching
- multilingual semantic retrieval
- weighted hybrid ranking
- terminology constraints
- local Hugging Face LLM translation
- number and terminology validation
- Streamlit interface
- command-line interface
- human approval and TM growth

## 1. Create an environment

```bash
python -m venv venv
source venv/bin/activate
```

Windows:

```bash 
.\venv312\Scripts\Activate.ps1
```

## 2. Install packages

```bash
pip install -r requirements.txt
```

For NVIDIA GPU systems, install the appropriate CUDA-enabled PyTorch build first.

## 3. Insert sample data

```bash
python seed_data.py
```

## 4. Run Streamlit

```bash
streamlit run app.py

or

uvicorn backend:app --reload --port 8000
or
python -m uvicorn backend:app --reload --port 8000
npm run dev
```

## 5. Run CLI

```bash
python cli.py \
  --text "The application should be submitted online before the deadline." \
  --source-language English \
  --target-language Hindi \
  --domain administrationstreamlit run app.py
```

## Local model

The default model is:

```text
Qwen/Qwen2.5-3B-Instruct
```

Change `llm_model` in `config.py` to a local folder or another Hugging Face causal language model.

Example:

```python
llm_model = "/home/user/models/Qwen2.5-7B-Instruct"
```

## Exact-match behavior

Approved exact matches are returned directly without loading the LLM. Use `--force-llm` or select **Force LLM generation** in Streamlit to generate a new translation.

## Notes

The first semantic retrieval call downloads the embedding model unless a local path is configured. The first LLM generation also downloads the model unless a local path is used.

For fully offline use, download both models in advance and replace their names in `config.py` with local paths.
