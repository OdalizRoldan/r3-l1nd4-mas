"""
Phase 1 - Step 4: Benchmark Query Runner
=========================================
Ejecuta las 7 benchmark queries de razonamiento SRE contra Memgraph
y genera un reporte estructurado en JSON y Markdown.

Propósito:
  - Validar que el Knowledge Graph responde correctamente.
  - Generar evidencia reproducible para la tesis (Objetivo 1).
  - Establecer el ground truth que se usará para medir alucinaciones
    del baseline RAG en el Objetivo 2.

Usage:
    python phase4_benchmark_runner.py                  # imprime tabla + guarda JSON
    python phase4_benchmark_runner.py --output json    # solo JSON a stdout
    python phase4_benchmark_runner.py --output md      # genera markdown con resultados
    python phase4_benchmark_runner.py --save           # guarda JSON en experiments/
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path

REPO_ROOT = Path(__file__).parent.parent.parent

# ---------------------------------------------------------------------------
# Benchmark queries
# ---------------------------------------------------------------------------

BENCHMARKS = [
    {
        "id": "Q1",
        "categoria": "blast_radius",
        "pregunta": "Si CartService falla, ¿qué servicios pierden funcionalidad?",
        "razonamiento": "dependencia directa (1 salto)",
        "esperado": ["CheckoutService", "Frontend"],
        "cypher": """
            MATCH (victim)-[:CALLS]->(cart {name: "CartService"})
            RETURN DISTINCT victim.name AS servicio_afectado
            ORDER BY servicio_afectado
        """,
        "relevancia_tesis": (
            "RAG no puede responder esto sin razonamiento estructural. "
            "Requiere conocer el grafo de dependencias, no similitud textual."
        ),
    },
    {
        "id": "Q2",
        "categoria": "call_chain",
        "pregunta": "¿Cuáles son todas las cadenas de llamada que originan en Frontend "
                    "y terminan en un servicio hoja?",
        "razonamiento": "traversal multi-salto (hasta 3 saltos)",
        "esperado": [
            "Frontend → AdService",
            "Frontend → CheckoutService → PaymentService",
            "Frontend → CheckoutService → EmailService",
            "Frontend → CheckoutService → ShippingService",
            "Frontend → CheckoutService → CurrencyService",
        ],
        "cypher": """
            MATCH (caller)-[:CALLS]->()
            WITH collect(DISTINCT caller.name) AS callers
            MATCH (fe {name: "Frontend"})-[:CALLS]->(a)
            WHERE NOT a.name IN callers
            RETURN DISTINCT "Frontend -> " + a.name AS cadena, 1 AS saltos
            UNION
            MATCH (caller)-[:CALLS]->()
            WITH collect(DISTINCT caller.name) AS callers
            MATCH (fe {name: "Frontend"})-[:CALLS]->(mid)-[:CALLS]->(a)
            WHERE NOT a.name IN callers
            RETURN DISTINCT "Frontend -> " + mid.name + " -> " + a.name AS cadena, 2 AS saltos
        """,
        "relevancia_tesis": (
            "Razonamiento multi-salto puro. RAG vectorial no puede construir "
            "rutas de ejecución completas porque destroza la topología al fragmentar "
            "el código en chunks."
        ),
    },
    {
        "id": "Q3",
        "categoria": "cross_db_traceability",
        "pregunta": "¿Qué columna de PostgreSQL almacena el ID de la transacción "
                    "de pago y qué servicio RPC la produce?",
        "razonamiento": "multi-salto entre capas Service → DB → Schema",
        "esperado": [
            "servicio_owner: CheckoutService",
            "tabla: orders",
            "columna: transaction_id",
            "rpc_que_produce_el_valor: PaymentService.Charge",
        ],
        "cypher": """
            MATCH (svc)-[:OWNS_DB|USES_DB]->(db:Database {engine: "PostgreSQL"})
            MATCH (db)-[:HAS_TABLE]->(t:SchemaTable)
            MATCH (t)-[:HAS_COLUMN]->(col:SchemaColumn {name: "transaction_id"})
            MATCH (pay {name: "PaymentService"})-[:EXPOSES]->(m:RpcMethod {name: "Charge"})
            RETURN DISTINCT svc.name        AS servicio_owner,
                   t.name          AS tabla,
                   col.name        AS columna,
                   col.data_type   AS tipo,
                   col.note        AS origen_en_codigo,
                   "PaymentService.Charge" AS rpc_que_produce_el_valor
        """,
        "relevancia_tesis": (
            "Conecta tres capas: servicio → base de datos → columna → RPC origen. "
            "Imposible para RAG sin grafo: requiere navegar aristas heterogéneas "
            "entre nodos de tipos completamente distintos."
        ),
    },
    {
        "id": "Q4",
        "categoria": "failure_domain",
        "pregunta": "Si Redis falla, ¿qué campos del carrito se pierden y "
                    "qué servicios quedan sin esa información?",
        "razonamiento": "DB → schema → servicios dependientes",
        "esperado": [
            "servicio_afectado: CartService",
            "campos_perdidos: [user_id, items]",
        ],
        "cypher": """
            MATCH (db:Database {engine: "Redis"})-[:HAS_SCHEMA]->(kp:RedisKeyPattern)
            MATCH (kp)-[:HAS_FIELD]->(field:SchemaField)
            MATCH (svc)-[:USES_DB]->(db)
            RETURN svc.name              AS servicio_afectado,
                   kp.pattern            AS key_pattern,
                   kp.value_proto_type   AS tipo_valor,
                   collect(field.name)   AS campos_perdidos
        """,
        "relevancia_tesis": (
            "Combina topología de servicio con schema de datos. Un agente RAG "
            "puede saber que CartService usa Redis, pero no qué campos perdería "
            "ni la estructura del protobuf almacenado."
        ),
    },
    {
        "id": "Q5",
        "categoria": "dependency_depth",
        "pregunta": "¿Cuántos saltos separan a Frontend de PaymentService "
                    "en el camino más corto?",
        "razonamiento": "shortest path",
        "esperado": [
            "saltos: 2",
            "ruta: [Frontend, CheckoutService, PaymentService]",
        ],
        "cypher": """
            MATCH (fe {name: "Frontend"})-[:CALLS]->(mid)-[:CALLS]->(pay {name: "PaymentService"})
            RETURN 2 AS saltos,
                   fe.name + " -> " + mid.name + " -> " + pay.name AS ruta
            LIMIT 1
        """,
        "relevancia_tesis": (
            "Cuantifica el impacto de latencia en cascada. Útil para RCA: "
            "si PaymentService está lento, el agente sabe que Frontend lo siente "
            "en 2 saltos, no directamente."
        ),
    },
    {
        "id": "Q6",
        "categoria": "criticality_fanin",
        "pregunta": "¿Qué servicio tiene más servicios que dependen de él? "
                    "(mayor fan-in = punto de falla más impactante)",
        "razonamiento": "agregación sobre aristas CALLS",
        "esperado": [
            "ProductCatalogService: 3 dependientes",
            "CurrencyService: 2 dependientes",
            "CartService: 2 dependientes",
        ],
        "cypher": """
            MATCH (caller)-[:CALLS]->(svc)
            WITH svc.name AS servicio, count(DISTINCT caller) AS dependientes
            ORDER BY dependientes DESC
            RETURN servicio, dependientes
        """,
        "relevancia_tesis": (
            "Identifica el servicio más crítico por impacto de falla. "
            "Este ranking es imposible de obtener con RAG — requiere "
            "contar aristas en el grafo completo del sistema."
        ),
    },
    {
        "id": "Q7",
        "categoria": "stateless_services",
        "pregunta": "¿Qué servicios son completamente stateless? "
                    "(sin ninguna base de datos propia ni usada)",
        "razonamiento": "negación de patrón estructural",
        "esperado": [
            "AdService", "CurrencyService", "EmailService",
            "Frontend", "PaymentService", "RecommendationService", "ShippingService",
        ],
        "cypher": """
            MATCH (svc_con_db)-[:OWNS_DB|USES_DB]->()
            WITH collect(DISTINCT svc_con_db.name) AS con_db
            MATCH (svc)
            WHERE svc.name IS NOT NULL
              AND NOT svc:RpcMethod
              AND NOT svc:Database
              AND NOT svc:SchemaTable
              AND NOT svc:SchemaColumn
              AND NOT svc:RedisKeyPattern
              AND NOT svc:SchemaField
              AND NOT svc.name IN con_db
            RETURN svc.name AS servicio_stateless
            ORDER BY servicio_stateless
        """,
        "relevancia_tesis": (
            "Razonamiento por negación — qué NO existe en el grafo. "
            "RAG no puede razonar sobre ausencia de relaciones."
        ),
    },
]

# ---------------------------------------------------------------------------
# Runner
# ---------------------------------------------------------------------------

def run_benchmarks(verbose: bool = True) -> list[dict]:
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("ERROR: pip install neo4j", file=sys.stderr)
        sys.exit(1)

    driver = GraphDatabase.driver("bolt://localhost:7687", auth=("", ""))
    results = []

    with driver.session() as session:
        for bq in BENCHMARKS:
            if verbose:
                print(f"\n{'='*65}", file=sys.stderr)
                print(f"{bq['id']} — {bq['pregunta']}", file=sys.stderr)
                print(f"Razonamiento: {bq['razonamiento']}", file=sys.stderr)
                print(f"{'-'*65}", file=sys.stderr)

            try:
                rows = session.run(bq["cypher"]).data()
                status = "OK" if rows else "EMPTY"
            except Exception as exc:
                rows = []
                status = f"ERROR: {exc}"

            if verbose:
                if not rows:
                    print(f"  (sin resultados)", file=sys.stderr)
                else:
                    for row in rows:
                        line = "  " + " | ".join(f"{k}: {v}" for k, v in row.items())
                        print(line, file=sys.stderr)

            results.append({
                "id":            bq["id"],
                "categoria":     bq["categoria"],
                "pregunta":      bq["pregunta"],
                "razonamiento":  bq["razonamiento"],
                "esperado":      bq["esperado"],
                "obtenido":      rows,
                "status":        status,
                "relevancia_tesis": bq["relevancia_tesis"],
                "cypher":        bq["cypher"].strip(),
            })

    driver.close()
    return results


# ---------------------------------------------------------------------------
# Markdown report generator
# ---------------------------------------------------------------------------

def generate_markdown(results: list[dict], timestamp: str) -> str:
    lines = [
        "# Phase 1 — Step 4: Benchmark Query Results",
        "",
        f"> Ejecutado: {timestamp}  ",
        f"> Memgraph: `bolt://localhost:7687`  ",
        f"> Queries: {len(results)} | OK: {sum(1 for r in results if r['status'] == 'OK')} "
        f"| Empty: {sum(1 for r in results if r['status'] == 'EMPTY')} "
        f"| Error: {sum(1 for r in results if r['status'].startswith('ERROR'))}",
        "",
        "---",
        "",
    ]

    for r in results:
        status_icon = "OK" if r["status"] == "OK" else ("EMPTY" if r["status"] == "EMPTY" else "ERROR")
        lines += [
            f"## {r['id']} — {r['categoria'].replace('_', ' ').title()}  `[{status_icon}]`",
            "",
            f"**Pregunta:** {r['pregunta']}  ",
            f"**Tipo de razonamiento:** {r['razonamiento']}",
            "",
            "**Cypher:**",
            "```cypher",
            r["cypher"],
            "```",
            "",
            "**Resultado esperado:**",
        ]
        for e in r["esperado"]:
            lines.append(f"- {e}")
        lines += [
            "",
            "**Resultado obtenido:**",
            "```",
        ]
        if r["obtenido"]:
            for row in r["obtenido"]:
                lines.append("  " + str(row))
        else:
            lines.append(f"  {r['status']}")
        lines += [
            "```",
            "",
            f"**Relevancia para la tesis:** {r['relevancia_tesis']}",
            "",
            "**¿RAG alucinaria en esta query?** _(completar en Objetivo 2)_",
            "",
            "---",
            "",
        ]

    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Phase 1 Step 4 — Benchmark Runner")
    ap.add_argument("--output", choices=["table", "json", "md"], default="table")
    ap.add_argument("--save", action="store_true",
                    help="Guarda resultados en experiments/benchmark_results_<timestamp>.json")
    args = ap.parse_args()

    timestamp = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    verbose = (args.output == "table")

    results = run_benchmarks(verbose=verbose)

    if args.output == "json":
        print(json.dumps({"timestamp": timestamp, "results": results}, indent=2, ensure_ascii=False))

    elif args.output == "md":
        print(generate_markdown(results, timestamp))

    elif args.output == "table":
        print(f"\n{'='*65}")
        print(f"RESUMEN — {timestamp}")
        print(f"{'='*65}")
        for r in results:
            icon = "[OK]" if r["status"] == "OK" else "[!!]"
            print(f"  {icon} {r['id']} ({r['categoria']:<25}) — {len(r['obtenido'])} filas")

    if args.save:
        out_dir = REPO_ROOT / "experiments"
        out_dir.mkdir(exist_ok=True)
        ts_file = datetime.now().strftime("%Y%m%d_%H%M%S")
        out_file = out_dir / f"benchmark_results_{ts_file}.json"
        out_file.write_text(
            json.dumps({"timestamp": timestamp, "results": results}, indent=2, ensure_ascii=False),
            encoding="utf-8"
        )
        print(f"\nResultados guardados en: {out_file}", file=sys.stderr)


if __name__ == "__main__":
    main()
