"""
Etapa 2.2 — RAG Baseline Agent (CLI entry-point)
=================================================
Smoke test del agente RAG centralizado contra los 5 escenarios de fallo de la Fase 2.

Pipeline por consulta:
  pregunta → ChromaDB top-k → LLM (provider de config/llm.yaml) → DiagnosisResult
El modelo se define en config/llm.yaml (por defecto: anthropic / claude-sonnet-4-6).
Cada ejecución se traza en LangSmith (proyecto configurado en .env).

Usage:
    python agent/rag_baseline_agent.py                       # smoke test 5 escenarios (1 pregunta c/u)
    python agent/rag_baseline_agent.py --scenario S1         # un solo escenario
    python agent/rag_baseline_agent.py --question "..."      # pregunta libre
    python agent/rag_baseline_agent.py --provider deepseek   # override del provider del YAML
    python agent/rag_baseline_agent.py --model claude-opus-4-8 --k 8
    python agent/rag_baseline_agent.py --save out.json       # guardar resultados
"""

import argparse
import json
import sys

from rag_agent import RagBaselineAgent
from rag_agent.config import DEFAULT_TOP_K
from rag_corpus.scenarios import FAULT_SCENARIOS


def _print_result(idx: int, total: int, result) -> None:
    print(f"\n{'=' * 78}", file=sys.stderr)
    print(f"[{idx}/{total}] scenario={result.scenario_id}  model={result.model}",
          file=sys.stderr)
    print(f"  latency: {result.latency_ms:.0f} ms  |  tokens in/out: "
          f"{result.input_tokens}/{result.output_tokens}", file=sys.stderr)
    print(f"  retrieved chunks ({len(result.retrieved_chunks)}):", file=sys.stderr)
    for c in result.retrieved_chunks:
        print(f"    - {c.id:<30}  d={c.distance:.4f}  "
              f"[{c.metadata.get('artifact_type')}]", file=sys.stderr)
    print(f"\n  Q: {result.question}")
    print(f"  A: {result.answer}\n")


def _smoke_test(agent: RagBaselineAgent, scenario_filter: str | None, k: int) -> list:
    results = []
    scenarios = [s for s in FAULT_SCENARIOS if not scenario_filter or s["scenario_id"] == scenario_filter]
    if not scenarios:
        print(f"[FAIL] scenario {scenario_filter} not found", file=sys.stderr)
        sys.exit(1)

    total = len(scenarios)
    for i, sc in enumerate(scenarios, 1):
        question = sc["evaluation_questions"][0]
        result   = agent.diagnose(question=question, scenario_id=sc["scenario_id"], k=k)
        _print_result(i, total, result)
        results.append(result)
    return results


def main() -> None:
    p = argparse.ArgumentParser(description="RAG Baseline Agent — Etapa 2.2")
    p.add_argument("--scenario", default=None, help="Run only one scenario (S1..S5)")
    p.add_argument("--question", default=None, help="Free-form question (overrides scenarios)")
    p.add_argument("--provider", default=None, help="Override provider from config/llm.yaml")
    p.add_argument("--model",    default=None, help="Override model from config/llm.yaml")
    p.add_argument("--k",        type=int, default=DEFAULT_TOP_K, help="Top-k retrieval")
    p.add_argument("--save",     default=None, help="Write results JSON to this path")
    args = p.parse_args()

    agent = RagBaselineAgent(provider=args.provider, model=args.model)

    if args.question:
        result = agent.diagnose(question=args.question, k=args.k)
        _print_result(1, 1, result)
        results = [result]
    else:
        results = _smoke_test(agent, args.scenario, args.k)

    if args.save:
        out = [r.to_dict() for r in results]
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=2)
        print(f"\n[OK] saved {len(out)} results to {args.save}", file=sys.stderr)


if __name__ == "__main__":
    main()
