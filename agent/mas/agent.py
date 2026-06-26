"""Facade for the single-agent MAS (Etapa 1, M2).

`MasAgent.diagnose()` runs the KG-navigator on one question and returns a
`MasDiagnosisResult` that is schema-compatible with the RAG baseline (fairness / CA4),
with tokens AGGREGATED across every LLM call of the ReAct loop (fairness #5).
"""

from __future__ import annotations

import time

from langchain_core.messages import AIMessage, HumanMessage

from rag_agent.config import load_llm_config

from .kg_tools import KGTools
from .navigator import build_navigator
from .state import MasDiagnosisResult


def _text(content) -> str:
    """Normalize an LLM message content (str or Anthropic content blocks) to text."""
    if isinstance(content, list):
        return " ".join(
            b.get("text", "") for b in content if isinstance(b, dict)
        ).strip()
    return content or ""


class MasAgent:
    """Single KG-navigator MAS. Same LLM/T as the baseline (config/llm.yaml)."""

    def __init__(self, cfg: dict | None = None, recursion_limit: int = 25,
                 verbose: bool = True):
        self.cfg = cfg or load_llm_config(verbose=verbose)
        self.model = self.cfg["resolved_model"]
        self.recursion_limit = recursion_limit

    def diagnose(self, question: str, scenario_id: str | None = None) -> MasDiagnosisResult:
        ledger: list[dict] = []
        kg = KGTools()
        prompt = question if not scenario_id else (
            f"[Fault scenario under investigation: {scenario_id}]\n{question}"
        )
        try:
            agent, _ = build_navigator(kg, ledger, cfg=self.cfg)
            t0 = time.perf_counter()
            result = agent.invoke(
                {"messages": [HumanMessage(content=prompt)]},
                config={"recursion_limit": self.recursion_limit},
            )
            latency_ms = (time.perf_counter() - t0) * 1000.0
        finally:
            kg.close()

        msgs = result["messages"]
        answer = _text(msgs[-1].content) if msgs else ""

        in_tok = out_tok = 0
        for m in msgs:
            um = getattr(m, "usage_metadata", None)
            if isinstance(m, AIMessage) and um:
                in_tok += um.get("input_tokens", 0)
                out_tok += um.get("output_tokens", 0)

        return MasDiagnosisResult(
            question=question, answer=answer, scenario_id=scenario_id,
            latency_ms=latency_ms, input_tokens=in_tok, output_tokens=out_tok,
            model=self.model, n_tool_calls=len(ledger), evidence=ledger,
        )
