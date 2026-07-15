"""MAS-KG demo CLI -- ultima red de seguridad sin navegador para el dia de la
defensa (si Streamlit fallara en el momento).

Espeja el patron de `agent/rag_baseline_agent.py` (`--question` libre,
`--scenario`, `--save`) pero para `MasAgent`, imprimiendo ademas el trace por
especialista (Finding: agente, claim, evidencia citada) que la UI visualiza.

Uso:
    uv run python agent/mas_demo_cli.py --question "..." --scenario S7
    uv run python agent/mas_demo_cli.py --question "..."                 # sin fallo
    uv run python agent/mas_demo_cli.py --question "..." --single-agent  # ablation
    uv run python agent/mas_demo_cli.py --question "..." --save out.json
"""

from __future__ import annotations

import argparse
import json
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from mas.agent import MasAgent


def _print_result(result) -> None:
    print(f"\n{'=' * 78}", file=sys.stderr)
    print(f"scenario={result.scenario_id}  model={result.model}", file=sys.stderr)
    print(f"  latencia: {result.latency_ms:.0f} ms  |  tokens in/out: "
          f"{result.input_tokens}/{result.output_tokens}  |  tool-calls: "
          f"{result.n_tool_calls}", file=sys.stderr)

    print("\n  --- trace por especialista (orden de consulta real) ---", file=sys.stderr)
    for f in result.evidence:
        claim = (f.get("claim") or "").replace("\n", " ")
        n_cites = len(f.get("edges_cited") or [])
        print(f"  [{f['agent'].upper()}] {claim[:160]}", file=sys.stderr)
        for e in f.get("edges_cited") or []:
            cy = " ".join((e.get("cypher") or "").split())
            print(f"      tool={e.get('tool')}  cypher={cy[:100]}", file=sys.stderr)
        if not n_cites:
            print("      (sin evidencia citada -- p.ej. veredicto contrafactual)",
                  file=sys.stderr)

    print(f"\n  Q: {result.question}")
    print(f"  A: {result.answer}\n")


def main() -> None:
    p = argparse.ArgumentParser(description="MAS-KG demo CLI")
    p.add_argument("--question", required=True, help="Pregunta libre")
    p.add_argument("--scenario", default=None, help="Fault scenario id (p.ej. S7, S0a)")
    p.add_argument("--single-agent", action="store_true", help="Ablation: sin MoE")
    p.add_argument("--no-counterfactual", action="store_true", help="Ablation: sin Capa 3")
    p.add_argument("--save", default=None, help="Guardar el resultado (to_dict) en esta ruta JSON")
    args = p.parse_args()

    agent = MasAgent(single_agent=args.single_agent,
                      counterfactual=not args.no_counterfactual)
    result = agent.diagnose(question=args.question, scenario_id=args.scenario)
    _print_result(result)

    if args.save:
        with open(args.save, "w", encoding="utf-8") as f:
            json.dump(result.to_dict(), f, ensure_ascii=False, indent=2)
        print(f"[OK] saved to {args.save}", file=sys.stderr)


if __name__ == "__main__":
    main()
