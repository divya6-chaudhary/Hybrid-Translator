import os
from typing import List, Dict, Optional
from dotenv import load_dotenv
import cohere

load_dotenv()  # reads .env file into environment variables


class LocalLLM:
    def __init__(self, model_name: str):
        self.model_name = model_name
        self.tokenizer = None
        self.model = None

    def load(self):
        if self.model is not None:
            return
        import torch
        from transformers import AutoTokenizer, AutoModelForCausalLM

        self.tokenizer = AutoTokenizer.from_pretrained(self.model_name, trust_remote_code=True)
        dtype = torch.float16 if torch.cuda.is_available() else torch.float32
        self.model = AutoModelForCausalLM.from_pretrained(
            self.model_name,
            torch_dtype=dtype,
            device_map="auto" if torch.cuda.is_available() else None,
            trust_remote_code=True,
            low_cpu_mem_usage=True,
        )
        if not torch.cuda.is_available():
            self.model.to("cpu")

    def generate(self, system_prompt: str, user_prompt: str,
                 max_new_tokens: int = 128, temperature: float = 0.1) -> str:
        import torch

        self.load()
        messages = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ]
        text = self.tokenizer.apply_chat_template(messages, tokenize=False, add_generation_prompt=True)
        inputs = self.tokenizer(text, return_tensors="pt")
        inputs = {k: v.to(self.model.device) for k, v in inputs.items()}
        with torch.inference_mode():
            output = self.model.generate(
                **inputs,
                max_new_tokens=max_new_tokens,
                do_sample=temperature > 0,
                temperature=max(temperature, 1e-5),
                repetition_penalty=1.05,
            )
        generated = output[0][inputs["input_ids"].shape[1]:]
        return self.tokenizer.decode(generated, skip_special_tokens=True).strip()


class CohereLLM:
    """LLM backend that calls Aya (or any Cohere-hosted model) via Cohere's
    API. Same interface as LocalLLM so translator.py doesn't need to change."""

    def __init__(self, model_name: str = "c4ai-aya-expanse-8b"):
        api_key = os.getenv("COHERE_API_KEY")
        if not api_key:
            raise ValueError(
                "COHERE_API_KEY not found. Add it to your .env file: "
                "COHERE_API_KEY=your_key_here"
            )
        self.client = cohere.ClientV2(api_key=api_key)
        self.model_name = model_name

    def generate(self, system_prompt: str, user_prompt: str,
                 max_new_tokens: int = 256, temperature: float = 0.1) -> str:
        try:
            response = self.client.chat(
                model=self.model_name,
                messages=[
                    {"role": "system", "content": system_prompt},
                    {"role": "user", "content": user_prompt},
                ],
                max_tokens=max_new_tokens,
                temperature=temperature,
            )
            return response.message.content[0].text.strip()
        except Exception as exc:
            raise RuntimeError(f"Cohere API call failed: {exc}") from exc


class OllamaLLM:
    """LLM backend that calls a locally-running Ollama server. Same
    interface as LocalLLM/CohereLLM so translator.py doesn't need to change."""

    def __init__(self, model_name: str = "aya-expanse:8b", base_url: str = "http://localhost:11434"):
        self.model_name = model_name
        self.base_url = base_url

    def generate(self, system_prompt: str, user_prompt: str,
                 max_new_tokens: int = 256, temperature: float = 0.1) -> str:
        import requests
        try:
            response = requests.post(
                f"{self.base_url}/api/chat",
                json={
                    "model": self.model_name,
                    "messages": [
                        {"role": "system", "content": system_prompt},
                        {"role": "user", "content": user_prompt},
                    ],
                    "stream": False,
                    "keep_alive": "10m",
                    "options": {
                        "temperature": temperature,
                        "num_predict": max_new_tokens,
                    },
                },
                timeout=(10, 300),
            )
            response.raise_for_status()
            return response.json()["message"]["content"].strip()
        except Exception as exc:
            raise RuntimeError(f"Ollama call failed: {exc}") from exc