"""Embedding clients for the RAG index (spec 007 FR12, plan §5 and §8).

Two candidates, compared in RDS-042:

- ``nomic-embed-text``: local, through Ollama (the v1 baseline's embedder);
- ``qwen3-embedding-8b``: ``Qwen/Qwen3-Embedding-8B`` on the OpenAI-compatible endpoint
  whose base URL is ``VLLM_BASE_URL`` (ephemeral ngrok URL, read from the environment or
  ``.env``, never committed).

Each model gets the document and query formatting its authors specify: nomic uses the
``search_document: `` / ``search_query: `` prefixes; Qwen3-Embedding embeds documents as is
and queries as ``Instruct: <task>\\nQuery: <text>``. Vectors are L2-normalised here, so the
index scores by dot product.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Protocol

import numpy as np
import requests

from agent_v2.knowledge.interface import ROOT

QWEN_TASK = ("Given a question about the services, operations and data stores of a software "
             "system, retrieve the source code or configuration that answers it")


class Embedder(Protocol):
    id: str

    def embed_documents(self, texts: list[str]) -> np.ndarray: ...

    def embed_query(self, text: str) -> np.ndarray: ...

    def describe(self) -> dict: ...


def _normalise(v: np.ndarray) -> np.ndarray:
    v = np.asarray(v, dtype=np.float32)
    n = np.linalg.norm(v, axis=-1, keepdims=True)
    if np.any(n == 0):
        raise ValueError("zero-norm embedding")
    return v / n


def _post(url: str, payload: dict, timeout: float, headers: dict | None = None,
          retries: int = 5) -> dict:
    """POST with retries on connection errors and 5xx (the ngrok tunnel drops connections)."""
    for attempt in range(retries):
        try:
            r = requests.post(url, json=payload, timeout=timeout, headers=headers or {})
            if r.status_code < 500:
                r.raise_for_status()
                return r.json()
            err: Exception = requests.HTTPError(f"{r.status_code} from {url}")
        except (requests.ConnectionError, requests.Timeout) as e:
            err = e
        time.sleep(min(60, 5 * 2 ** attempt))
    raise err


def env_value(name: str) -> str | None:
    """Environment first, then the main checkout's .env (only the named key is read)."""
    if os.environ.get(name):
        return os.environ[name]
    for env in (ROOT / ".env", ROOT.parents[1] / ".env"):
        if env.is_file():
            for line in env.read_text(encoding="utf-8").splitlines():
                if line.startswith(name + "="):
                    return line.split("=", 1)[1].strip().strip('"') or None
    return None


class OllamaEmbedder:
    def __init__(self, model: str = "nomic-embed-text", host: str = "http://localhost:11434",
                 batch: int = 32, timeout: float = 300):
        self.id, self.model, self.host, self.batch, self.timeout = model, model, host, batch, timeout

    def _embed(self, texts: list[str]) -> np.ndarray:
        out = []
        for i in range(0, len(texts), self.batch):
            out.extend(_post(f"{self.host}/api/embed",
                             {"model": self.model, "input": texts[i:i + self.batch]},
                             self.timeout)["embeddings"])
        return _normalise(np.array(out))

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed([f"search_document: {t}" for t in texts])

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([f"search_query: {text}"])[0]

    def describe(self) -> dict:
        digest = None
        try:
            tags = requests.get(f"{self.host}/api/tags", timeout=30).json()["models"]
            digest = next((m["digest"] for m in tags if m["name"].split(":")[0] == self.model), None)
        except requests.RequestException:
            pass
        return {"id": self.id, "provider": "ollama", "model": self.model, "digest": digest}


class OpenAICompatEmbedder:
    def __init__(self, model: str = "Qwen/Qwen3-Embedding-8B", base_url_env: str = "VLLM_BASE_URL",
                 id: str = "qwen3-embedding-8b", batch: int = 32, timeout: float = 300):
        self.id, self.model, self.base_url_env = id, model, base_url_env
        self.batch, self.timeout = batch, timeout

    def _base(self) -> str:
        url = env_value(self.base_url_env)
        if not url:
            raise RuntimeError(f"{self.base_url_env} is not set (environment or .env)")
        url = url.rstrip("/")
        return url if url.endswith("/v1") else url + "/v1"

    def _embed(self, texts: list[str]) -> np.ndarray:
        base, out = self._base(), []
        headers = {"ngrok-skip-browser-warning": "1"}
        for i in range(0, len(texts), self.batch):
            data = sorted(_post(f"{base}/embeddings",
                                {"model": self.model, "input": texts[i:i + self.batch]},
                                self.timeout, headers)["data"], key=lambda d: d["index"])
            out.extend(d["embedding"] for d in data)
        return _normalise(np.array(out))

    def embed_documents(self, texts: list[str]) -> np.ndarray:
        return self._embed(texts)

    def embed_query(self, text: str) -> np.ndarray:
        return self._embed([f"Instruct: {QWEN_TASK}\nQuery: {text}"])[0]

    def describe(self) -> dict:
        # The endpoint URL is ephemeral and is not recorded; the model entry is.
        entry = None
        try:
            models = requests.get(f"{self._base()}/models", timeout=30,
                                  headers={"ngrok-skip-browser-warning": "1"}).json()["data"]
            entry = next((m for m in models if m["id"] == self.model), None)
        except (requests.RequestException, RuntimeError):
            pass
        return {"id": self.id, "provider": "openai_compat", "model": self.model,
                "base_url_env": self.base_url_env, "models_entry": entry}


EMBEDDERS = {"nomic-embed-text": lambda: OllamaEmbedder(),
             "qwen3-embedding-8b": lambda: OpenAICompatEmbedder()}


def make_embedder(name: str) -> Embedder:
    if name not in EMBEDDERS:
        raise ValueError(f"unknown embedder {name!r}; expected one of {sorted(EMBEDDERS)}")
    return EMBEDDERS[name]()


def default_cache_dir() -> Path:
    return ROOT / "experiments/v2/rag/cache"
