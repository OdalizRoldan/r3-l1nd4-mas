"""Smoke test de tool calling por modelo (benchmark v2, grid multi-modelo).

Antes de comprometer el grid factorial {RAG, MAS} x {modelo}, verifica que cada modelo
del endpoint local (OpenAI-compatible, bloque `llm.local` de config/llm.yaml) sostiene
el loop ReAct del KG-navigator: emite tool calls validos, tolera las 9 tools de Capa 0
y produce una respuesta final. AIOpsLab identifica el uso invalido de APIs como modo de
fallo dominante en agentes — este smoke lo mide ANTES de gastar corridas completas.

Corre 1 escenario (default S4) en modo single-agent (navigator puro: es la superficie
de tool calling real, sin el costo del MoE) y reporta por modelo:
  - tool calls intentados / fallidos (tasa de error)
  - tools distintas usadas, tokens, latencia
  - PASS/FAIL (respuesta no vacia, >=1 tool call, tasa de error <= 25%)

Requiere Memgraph arriba y poblado (fases 1-3) y el endpoint local sirviendo.

Usage:
    uv run python agent/mas_model_smoke.py --models openai/gpt-oss-120b
    uv run python agent/mas_model_smoke.py \
        --models openai/gpt-oss-120b mistralai/Mistral-Small-3.2-24B-Instruct-2506 \
        --scenario S4
    uv run python agent/mas_model_smoke.py --provider anthropic   # sanity vs Sonnet
"""

from __future__ import annotations

import argparse
import sys
import time

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langgraph.errors import GraphRecursionError

from rag_agent.config import load_llm_config
from rag_agent.llm import create_llm_from_config
from rag_corpus.scenarios import FAULT_SCENARIOS

from mas.kg_tools import KGTools
from mas.llm_util import sum_tokens, text_of
from mas.navigator import build_navigator

MAX_ERROR_RATE = 0.25


def _is_error_tool_msg(m: ToolMessage) -> bool:
    """Tool call fallido: invalido para LangGraph (status=error: tool inexistente o args
    que no validan) o ejecutado pero con error de Capa 0 (el JSON {"error": ...} de safe())."""
    if getattr(m, "status", None) == "error":
        return True
    content = m.content if isinstance(m.content, str) else str(m.content)
    return content.lstrip().startswith('{"error"')


def smoke_model(provider: str, model: str | None, question: str, scenario_id: str,
                recursion_limit: int, timeout: float) -> dict:
    """Corre el navigator con un modelo y devuelve las metricas de tool calling."""
    cfg = load_llm_config(provider_override=provider, model_override=model, verbose=False)
    cfg.setdefault("request_timeout", timeout)
    cfg.setdefault("max_retries", 2)
    resolved = f"{cfg['provider']}/{cfg['resolved_model']}"

    out = {"model": resolved, "attempted": 0, "errored": 0, "distinct_tools": 0,
           "input_tokens": 0, "output_tokens": 0, "latency_s": 0.0,
           "answer_chars": 0, "fail_reason": None}

    prompt = f"[Fault scenario under investigation: {scenario_id}]\n{question}"
    ledger: list[dict] = []
    kg = KGTools()
    try:
        llm = create_llm_from_config(cfg)
        agent = build_navigator(kg, ledger, llm)
        t0 = time.perf_counter()
        result = agent.invoke({"messages": [HumanMessage(content=prompt)]},
                              config={"recursion_limit": recursion_limit})
        out["latency_s"] = round(time.perf_counter() - t0, 1)
        msgs = result["messages"]
    except GraphRecursionError:
        out["latency_s"] = round(time.perf_counter() - t0, 1)
        out["fail_reason"] = f"no convergio en {recursion_limit} pasos (recursion limit)"
        return out
    except Exception as e:  # noqa: BLE001 - un modelo caido no debe abortar el smoke
        out["fail_reason"] = f"{type(e).__name__}: {e}"
        return out
    finally:
        kg.close()

    tool_names: set[str] = set()
    for m in msgs:
        if isinstance(m, AIMessage) and m.tool_calls:
            out["attempted"] += len(m.tool_calls)
            tool_names |= {tc["name"] for tc in m.tool_calls}
        elif isinstance(m, ToolMessage) and _is_error_tool_msg(m):
            out["errored"] += 1
    out["distinct_tools"] = len(tool_names)
    out["input_tokens"], out["output_tokens"] = sum_tokens(msgs)
    out["answer_chars"] = len(text_of(msgs[-1].content)) if msgs else 0

    if out["answer_chars"] == 0:
        out["fail_reason"] = "respuesta final vacia"
    elif out["attempted"] == 0:
        out["fail_reason"] = "0 tool calls (no ejercio el KG: respuesta no grounded)"
    elif out["errored"] / out["attempted"] > MAX_ERROR_RATE:
        out["fail_reason"] = (f"tasa de error de tool calls "
                              f"{out['errored']}/{out['attempted']} > {MAX_ERROR_RATE:.0%}")
    return out


def main() -> None:
    p = argparse.ArgumentParser(description="Smoke de tool calling por modelo (grid v2)")
    p.add_argument("--models", nargs="+", default=[None],
                   help="Model ids del endpoint (default: el model del bloque del provider)")
    p.add_argument("--provider", default="local",
                   help="Provider de config/llm.yaml (default: local)")
    p.add_argument("--scenario", default="S4", help="Escenario de fallo (S1..S5)")
    p.add_argument("--recursion-limit", type=int, default=20,
                   help="Igual al default de MasAgent")
    p.add_argument("--timeout", type=float, default=120.0,
                   help="Timeout por request (los modelos locales pueden ser lentos)")
    args = p.parse_args()

    scenario = next((s for s in FAULT_SCENARIOS if s["scenario_id"] == args.scenario), None)
    if scenario is None:
        ids = [s["scenario_id"] for s in FAULT_SCENARIOS]
        print(f"[FAIL] escenario '{args.scenario}' no existe; usa uno de {ids}",
              file=sys.stderr)
        sys.exit(1)
    question = scenario["evaluation_questions"][0]
    print(f"Escenario {args.scenario}: {question[:80]}", file=sys.stderr)

    rows: list[dict] = []
    for m in args.models:
        label = m or f"(default de '{args.provider}')"
        print(f"\n--- {label} ---", file=sys.stderr)
        r = smoke_model(args.provider, m, question, args.scenario,
                        args.recursion_limit, args.timeout)
        rows.append(r)
        status = "FAIL" if r["fail_reason"] else "PASS"
        print(f"[{status}] {r['model']}: tools {r['attempted']} intentados / "
              f"{r['errored']} fallidos, {r['distinct_tools']} distintas, "
              f"{r['input_tokens']}+{r['output_tokens']} tok, {r['latency_s']}s"
              + (f"  -> {r['fail_reason']}" if r["fail_reason"] else ""), file=sys.stderr)

    print("\n=== Smoke tool calling por modelo ===")
    print(f"{'modelo':<52} {'calls':>5} {'err':>4} {'tools':>5} "
          f"{'tokens':>12} {'lat(s)':>7}  estado")
    ok = True
    for r in rows:
        status = "FAIL" if r["fail_reason"] else "PASS"
        ok = ok and not r["fail_reason"]
        print(f"{r['model']:<52} {r['attempted']:>5} {r['errored']:>4} "
              f"{r['distinct_tools']:>5} "
              f"{r['input_tokens']:>6}+{r['output_tokens']:<5} {r['latency_s']:>7}  "
              f"{status}" + (f"  ({r['fail_reason']})" if r["fail_reason"] else ""))
    print("=" * 37)
    if not ok:
        print("SMOKE FAILED — revisar modelos marcados antes de correr el grid")
        sys.exit(1)
    print("ALL GREEN — modelos aptos para el grid")


if __name__ == "__main__":
    main()
