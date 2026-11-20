"""
Demo de la Capa 3 para la charla AWS (spec 006): validacion estructural sin LLM
================================================================================
Llama directamente a `verify_hypothesis` (la misma funcion que el orquestador usa como
tool `verify_root_cause`) sobre los logs de un escenario y una lista de hipotesis. No
hay modelo ni aleatoriedad: con el mismo grafo y los mismos logs, el veredicto es
siempre el mismo, asi que la demo no depende de la red ni de cuotas de API.

Casos preparados:
  S4  -> redis-cart (el falso positivo del RAG) REJECTED; PaymentService CONFIRMED.
  S7  -> limite conocido: rechaza RecommendationService (la causa real, un OOM
         silencioso) porque los logs lo muestran "sano"; confirma Frontend.

Requiere Memgraph v1 en bolt :7687 (infrastructure/memgraph/).

Uso:
    uv run python agent/talk_layer3_demo.py                       # S4
    uv run python agent/talk_layer3_demo.py --case S7
    uv run python agent/talk_layer3_demo.py --scenario S9 --hypothesis AdService CurrencyService
"""

from __future__ import annotations

import argparse
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from mas.counterfactual import verify_hypothesis
from mas.kg_tools import KGTools
from mas.log_tools import get_scenario_logs

CASES = {
    "S4": ["redis-cart", "CartService", "PaymentService"],
    "S7": ["RecommendationService", "Frontend"],
}


def main() -> None:
    p = argparse.ArgumentParser(description="Demo determinista de la Capa 3")
    p.add_argument("--case", choices=sorted(CASES), default="S4")
    p.add_argument("--scenario", default=None, help="Escenario libre (p.ej. S9)")
    p.add_argument("--hypothesis", nargs="+", default=None, help="Hipotesis a validar")
    p.add_argument("--show-logs", action="store_true")
    args = p.parse_args()

    sid = args.scenario or args.case
    hyps = args.hypothesis or CASES.get(sid)
    if not hyps:
        p.error("--hypothesis es obligatorio con un --scenario sin caso preparado")

    logs = get_scenario_logs(sid).data
    if args.show_logs:
        print(f"\nLogs observables de {sid}:")
        for line in logs:
            print(f"  {line}")

    kg = KGTools()
    try:
        print(f"\nCapa 3 -- validacion estructural de hipotesis sobre {sid} (sin LLM)\n")
        for h in hyps:
            r = verify_hypothesis(kg, logs, h)
            print(f"  hipotesis: {r.hypothesis:<22} -> {r.verdict.upper()}")
            print(f"    prediccion (si cae): {r.predicted_failing}")
            print(f"    observado fallando:  {r.observed_failing}")
            if r.under_explained:
                print(f"    sin explicar:        {r.under_explained}")
            if r.over_predicted:
                print(f"    predice caidos pero estan sanos: {r.over_predicted}")
            print(f"    motivo: {r.reason}\n")
    finally:
        kg.close()


if __name__ == "__main__":
    main()
