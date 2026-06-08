"""Data types returned by the RAG baseline agent."""

from dataclasses import dataclass, field


@dataclass
class RetrievedChunk:
    id: str
    text: str
    metadata: dict
    distance: float


@dataclass
class DiagnosisResult:
    question: str
    answer: str
    scenario_id: str | None
    latency_ms: float
    input_tokens: int
    output_tokens: int
    retrieved_chunks: list[RetrievedChunk] = field(default_factory=list)
    model: str = ""
    trace_url: str | None = None

    def to_dict(self) -> dict:
        return {
            "question": self.question,
            "scenario_id": self.scenario_id,
            "answer": self.answer,
            "latency_ms": round(self.latency_ms, 2),
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "model": self.model,
            "trace_url": self.trace_url,
            "retrieved_chunks": [
                {"id": c.id, "distance": round(c.distance, 4), "metadata": c.metadata}
                for c in self.retrieved_chunks
            ],
        }
