"""Graba los reportes del demo de defensa (`agent/demo_ui.py`, modo "grabado").

Correr ANTES de la defensa, con la API y Memgraph arriba, sin presion de
tiempo -- NUNCA durante la demo en vivo. Para cada escenario, corre 3
repeticiones reales por sistema (mismo scoring que la evaluacion real --
`demo_common.run_reps`) y escribe el reporte completo (`reps` + `aggregate`)
en `experiments/demo_traces/{key}__rag.json` y `{key}__mas.json`.

Idempotente por escenario (`--only`). Cada corrida completa (4 escenarios x 2
sistemas x 3 repeticiones) implica ~24 llamadas al sistema bajo prueba mas
las llamadas de scoring (extraccion de alucinacion + juez) -- puede tomar
varios minutos y tiene costo real de API.

Uso:
    uv run python agent/record_demo_traces.py              # los 4 escenarios
    uv run python agent/record_demo_traces.py --only B,C   # solo esos
    uv run python agent/record_demo_traces.py --only C --reps 1   # smoke rapido

Nota para el escenario D (grafo perturbado -- ver demo_scenarios.SCENARIOS["D"].note):
El grafo perturbado REEMPLAZA al grafo base en la misma instancia de Memgraph
(Fase 1 hace DETACH DELETE al reconstruir). Antes de `--only D`:

    uv run python -m agent.kg_pipeline.phase1_proto_parser \\
        --profile config/system_profile_perturbed.yaml --execute
    uv run python -m agent.kg_pipeline.phase2_manifest_parser \\
        --profile config/system_profile_perturbed.yaml --execute
    uv run python -m agent.kg_pipeline.phase3_db_schema_extractor \\
        --profile config/system_profile_perturbed.yaml --execute

Y, antes de la defensa (para que A/B/C en vivo corran contra el grafo
correcto), reconstruir el grafo BASE (las mismas 3 fases sin --profile).
"""

from __future__ import annotations

import argparse
import json
import sys

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from demo_common import TRACES_DIR, run_reps
from demo_scenarios import DemoScenario, ORDER, SCENARIOS


def record_system(system: str, sc: DemoScenario, reps: int) -> dict:
    if system == "mas" and sc.scenario_id == "S6":
        # D usa los logs renombrados del set perturbado (BEN-011): reusa el
        # mismo parche que mas_eval_runner.py aplica con --perturbed, sin
        # tocar agent/mas/log_tools.py (core congelado, RNF2).
        from mas_eval_runner import patch_perturbed_logs
        patch_perturbed_logs()
    return run_reps(
        system, sc.question, scenario_id=sc.scenario_id, reference=sc.reference,
        expected_services=sc.expected_services, collection=sc.collection, reps=reps,
    )


def main() -> None:
    p = argparse.ArgumentParser(description="Graba los reportes del demo de defensa")
    p.add_argument("--only", default=None,
                   help="Subconjunto de escenarios separados por coma, p.ej. 'B,C' "
                        "(default: los 4)")
    p.add_argument("--reps", type=int, default=3,
                   help="Repeticiones por sistema (default: 3, igual que la evaluacion real)")
    args = p.parse_args()

    keys = [k.strip() for k in args.only.split(",")] if args.only else ORDER
    TRACES_DIR.mkdir(parents=True, exist_ok=True)

    for key in keys:
        sc = SCENARIOS[key]
        print(f"\n=== {sc.label} ===", file=sys.stderr)

        for system, label in (("rag", "RAG"), ("mas", "MAS-KG")):
            print(f"  [{label}] ejecutando {args.reps} repeticion(es)...", file=sys.stderr)
            record = record_system(system, sc, args.reps)
            (TRACES_DIR / f"{sc.key}__{system}.json").write_text(
                json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
            agg = record["aggregate"]
            print(f"  [{label}] OK  latencia_media={agg['latency_ms_mean']:.0f} ms  "
                  f"score_medio={agg.get('score_mean', 'NA')}  "
                  f"blast_f1_medio={agg['blast_f1_mean']}", file=sys.stderr)

    print(f"\n[OK] reportes guardados en {TRACES_DIR}", file=sys.stderr)


if __name__ == "__main__":
    main()
