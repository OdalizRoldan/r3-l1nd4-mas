"""Facade for the MAS (Etapa 1).

`MasAgent.diagnose()` runs either the full MoE (default) or the single KG-navigator
(`single_agent=True`, the `--single-agent` ablation) on one question, returning a
`MasDiagnosisResult` schema-compatible with the RAG baseline. Tokens are AGGREGATED across
EVERY LLM call — orchestrator + all specialists (fairness #5). Findings are dumped to JSONL
(working memory, RF5).
"""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from langchain_core.messages import HumanMessage

from rag_agent.config import load_llm_config
from rag_agent.llm import create_llm_from_config

from .kg_tools import KGTools
from .llm_util import sum_tokens, text_of
from .memory import dump_findings_jsonl
from .navigator import build_navigator
from .orchestrator import build_orchestrator
from .state import MasDiagnosisResult

REPO_ROOT = Path(__file__).resolve().parents[2]
FINDINGS_JSONL = REPO_ROOT / "experiments" / "mas_findings.jsonl"


class MasAgent:
    """The proposed MAS. Default = MoE (3 specialists + orchestrator). `single_agent=True`
    runs only the KG-navigator (the ablation). Same LLM/T as the baseline."""

    def __init__(self, cfg: dict | None = None, single_agent: bool = False,
                 recursion_limit: int = 20, verbose: bool = True):
        self.cfg = cfg or load_llm_config(verbose=verbose)
        self.model = self.cfg["resolved_model"]
        self.llm = create_llm_from_config(self.cfg)
        self.single_agent = single_agent
        self.recursion_limit = recursion_limit

    def diagnose(self, question: str, scenario_id: str | None = None) -> MasDiagnosisResult:
        prompt = question if not scenario_id else (
            f"[Fault scenario under investigation: {scenario_id}]\n{question}"
        )
        kg = KGTools()
        findings: list[dict] = []
        try:
            t0 = time.perf_counter()
            if self.single_agent:
                ledger: list[dict] = []
                agent = build_navigator(kg, ledger, self.llm)
                result = agent.invoke(
                    {"messages": [HumanMessage(content=prompt)]},
                    config={"recursion_limit": self.recursion_limit},
                )
                msgs = result["messages"]
                in_tok, out_tok = sum_tokens(msgs)
                answer = text_of(msgs[-1].content) if msgs else ""
                findings = [{"agent": "navigator", "claim": answer, "edges_cited": ledger}]
            else:
                accounting = {"in": 0, "out": 0}
                orch = build_orchestrator(self.llm, kg, findings, accounting)
                result = orch.invoke(
                    {"messages": [HumanMessage(content=prompt)]},
                    config={"recursion_limit": self.recursion_limit},
                )
                msgs = result["messages"]
                o_in, o_out = sum_tokens(msgs)
                in_tok, out_tok = accounting["in"] + o_in, accounting["out"] + o_out
                answer = text_of(msgs[-1].content) if msgs else ""
            latency_ms = (time.perf_counter() - t0) * 1000.0
        finally:
            kg.close()

        run_id = datetime.now().strftime("%Y%m%dT%H%M%S")
        dump_findings_jsonl(FINDINGS_JSONL, run_id, scenario_id, findings)

        n_tool_calls = sum(len(f.get("edges_cited", [])) for f in findings)
        return MasDiagnosisResult(
            question=question, answer=answer, scenario_id=scenario_id,
            latency_ms=latency_ms, input_tokens=in_tok, output_tokens=out_tok,
            model=self.model, n_tool_calls=n_tool_calls, evidence=findings,
        )
