"""RagBaselineAgent — orchestrates retrieval + DeepSeek diagnosis."""

import time

from langchain_core.messages import HumanMessage, SystemMessage
from langsmith import traceable

from .config import DEFAULT_EMBED_MODEL, DEFAULT_TOP_K, load_llm_config
from .llm import create_llm_from_config
from .prompts import SYSTEM_PROMPT, format_user_message
from .retriever import ChromaRetriever
from .types import DiagnosisResult


class RagBaselineAgent:
    """Etapa 2.2 — RAG centralizado baseline.

    Pipeline: pregunta → ChromaDB top-k → LLM (system + context+question) → respuesta.
    El modelo se define en config/llm.yaml (provider activo: anthropic / Claude Sonnet 4.6).
    Cada llamada se traza en LangSmith (proyecto definido en .env).
    """

    def __init__(
        self,
        provider: str | None = None,
        model: str | None = None,
        embed_model: str = DEFAULT_EMBED_MODEL,
        collection: str | None = None,
        verbose: bool = True,
    ):
        cfg = load_llm_config(provider_override=provider, model_override=model, verbose=verbose)
        self.provider     = cfg["provider"]
        self.model        = cfg["resolved_model"]
        retriever_kwargs  = {"embed_model": embed_model}
        if collection:
            retriever_kwargs["collection_name"] = collection
        self.retriever    = ChromaRetriever(**retriever_kwargs)
        self.llm          = create_llm_from_config(cfg)
        self.langsmith_on = cfg["tracing"]

    @traceable(name="rag_diagnose")
    def diagnose(
        self,
        question: str,
        scenario_id: str | None = None,
        k: int = DEFAULT_TOP_K,
    ) -> DiagnosisResult:
        t0 = time.perf_counter()

        # 1. Retrieval
        chunks = self.retriever.retrieve(question, k=k)

        # 2. LLM call (traced automatically by LangSmith)
        messages = [
            SystemMessage(content=SYSTEM_PROMPT),
            HumanMessage(content=format_user_message(question, [c.text for c in chunks])),
        ]
        response = self.llm.invoke(messages)

        latency_ms = (time.perf_counter() - t0) * 1000.0

        # 3. Token usage (DeepSeek follows OpenAI usage_metadata shape)
        usage = getattr(response, "usage_metadata", None) or {}
        return DiagnosisResult(
            question=question,
            answer=response.content,
            scenario_id=scenario_id,
            latency_ms=latency_ms,
            input_tokens=usage.get("input_tokens", 0),
            output_tokens=usage.get("output_tokens", 0),
            retrieved_chunks=chunks,
            model=self.model,
        )
