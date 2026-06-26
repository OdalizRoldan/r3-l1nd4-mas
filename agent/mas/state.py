"""LangGraph state primitives and the MAS diagnosis result type.

`Finding` is the unit of WORKING MEMORY (constitution §3.7 / spec RF5): a structured
claim an agent derived from the System KG during a single diagnosis, plus the graph
edges that back it. It carries NO external knowledge and is ephemeral per query.

`MasDiagnosisResult` mirrors `rag_agent.types.DiagnosisResult` (fairness / CA4) so the
MAS and the baseline serialize to the same shape, with MAS-specific provenance added.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass
class Finding:
    """A structural claim derived from the KG by one agent, with its evidence."""

    agent: str                                              # who produced it (M2: "navigator")
    claim: str                                              # the claim, in words
    edges_cited: list[dict] = field(default_factory=list)   # ToolResult dicts backing it
    confidence: float = 1.0

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class MasDiagnosisResult:
    """Schema-compatible with the RAG baseline result, plus cited graph evidence."""

    question: str
    answer: str
    scenario_id: str | None
    latency_ms: float
    input_tokens: int
    output_tokens: int
    model: str = ""
    n_tool_calls: int = 0
    evidence: list[dict] = field(default_factory=list)   # ToolResult dicts (tool,data,cypher,params)
    trace_url: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "scenario_id": self.scenario_id,
            "answer": self.answer,
            "latency_ms": round(self.latency_ms, 2),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "model": self.model,
            "trace_url": self.trace_url,
            "n_tool_calls": self.n_tool_calls,
            "evidence": self.evidence,
        }
