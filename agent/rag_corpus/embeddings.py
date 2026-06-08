"""Ollama embedding function — ChromaDB 1.5.x compatible."""

import requests


class OllamaEmbeddingFunction:
    """Calls Ollama /api/embeddings. Implements the EmbeddingFunction contract
    that ChromaDB 1.5+ validates on collection get/create."""

    def __init__(self, model: str = "nomic-embed-text", base_url: str = "http://localhost:11434"):
        self.model    = model
        self.base_url = base_url.rstrip("/")

    def _embed_one(self, text: str) -> list[float]:
        resp = requests.post(
            f"{self.base_url}/api/embeddings",
            json={"model": self.model, "prompt": text},
            timeout=60,
        )
        resp.raise_for_status()
        return resp.json()["embedding"]

    def __call__(self, input) -> list[list[float]]:
        if isinstance(input, str):
            return [self._embed_one(input)]
        return [self._embed_one(t) for t in input]

    # ── ChromaDB 1.5+ EmbeddingFunction contract ──────────────────────────────
    def embed_documents(self, input) -> list[list[float]]:
        return self(input)

    def embed_query(self, input) -> list[list[float]]:
        if isinstance(input, str):
            return [self._embed_one(input)]
        return [self._embed_one(t) for t in input]

    def name(self) -> str:
        return f"ollama_{self.model.replace('-', '_')}"

    def get_config(self) -> dict:
        return {"model": self.model, "base_url": self.base_url}

    @classmethod
    def build_from_config(cls, config: dict) -> "OllamaEmbeddingFunction":
        return cls(model=config["model"], base_url=config["base_url"])

    def default_space(self) -> str:
        return "cosine"

    def supported_spaces(self) -> list[str]:
        return ["cosine", "l2", "ip"]
