"""
BEN-004 — Benchmark v2 builder (spec 004, plan.md §1/§3)
=========================================================
Assembles and freezes the v2 evaluation set (~54 queries) into
`experiments/eval_set_v2.json`. Four blocks:

  1. ~27 KG-template questions, ground truth derived automatically by Cypher
     (gt_source="auto-cypher", zero curation). Includes the 7 v1 benchmark
     queries (Q1-Q7) VERBATIM, reusing rag_eval_runner.build_eval_items() so
     there is no risk of drift -- required for v1-v2 comparability by
     intersection (plan.md §3).
  2. 10 questions from S1-S5: the 5 already-used v1 questions (verbatim, same
     source) + 5 newly curated second questions with their own references
     (plan.md §1: "curar referencia por pregunta").
  3. 15 questions from S6-S10 (3 each), already curated in
     agent/rag_corpus/scenarios.py::FAULT_SCENARIOS_V2.
  4. 4 no-fault controls S0a-S0d, already curated in
     agent/rag_corpus/scenarios.py::CONTROL_SCENARIOS.

Deterministic and re-executable: re-running against an unchanged BASE (not
perturbed) KG profile reproduces the same content. Requires Memgraph up
(infrastructure/memgraph) with the base system_profile.

Usage:
    uv run python agent/benchmark_v2_builder.py --dry-run   # list + counts, no write
    uv run python agent/benchmark_v2_builder.py             # freeze eval_set_v2.json
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from rag_agent.kg_client import KGClient, build_service_vocab, extract_services
from rag_corpus.scenarios import (
    CONTROL_SCENARIOS,
    FAULT_SCENARIOS,
    FAULT_SCENARIOS_V2,
)
from rag_eval_runner import BLAST_APPLICABLE_CATEGORIES, build_eval_items

REPO_ROOT = Path(__file__).parent.parent
OUT_FILE = REPO_ROOT / "experiments" / "eval_set_v2.json"


# --------------------------------------------------------------------------- #
# Block 1a — the 7 v1 KG-benchmark items, reused verbatim (no reimplementation)
# --------------------------------------------------------------------------- #

def v1_kg_benchmark_items(vocab: dict[str, str]) -> list[dict]:
    v1_items = build_eval_items(vocab)  # 7 benchmark + 5 scenario (kind=="scenario")
    items = [it for it in v1_items if it["kind"] == "benchmark"]
    for it in items:
        it["task_level"] = "localizacion"
        it["fault_type"] = "ninguno"
        it["gt_source"] = "auto-cypher"
    return items


# --------------------------------------------------------------------------- #
# Block 1b — ~20 new KG templates. Structural facts only (fan-in / topology /
# schema), phrased so the ground truth is honest by construction. Deliberately
# NOT phrased as "who loses functionality" for the 8 new blast_radius targets
# (unlike v1 Q1's phrasing for CartService): AdService and EmailService also
# have a structural caller, but S5/S10 established (via real behavior, not
# graph structure) that their callers degrade gracefully -- a naive
# "pierde funcionalidad" claim would be wrong for those two. The structural
# "who calls X" framing is correct for all 8 without exception.
# --------------------------------------------------------------------------- #

def _mk(id_, category, question, reference, expected_services,
        task_level="localizacion", fault_type="ninguno"):
    return {
        "id": id_,
        "kind": "benchmark",
        "category": category,
        "question": question,
        "reference": reference,
        "expected_services": sorted(expected_services),
        "task_level": task_level,
        "fault_type": fault_type,
        "gt_source": "auto-cypher",
        "blast_applicable": category in BLAST_APPLICABLE_CATEGORIES,
    }


def blast_radius_templates(kg: KGClient) -> list[dict]:
    """One per service with non-trivial fan-in (>0 callers), excluding
    CartService (preserved as v1 Q1 in block 1a)."""
    rows = kg.run(
        """
        MATCH (caller)-[:CALLS]->(svc)
        RETURN svc.name AS servicio, count(DISTINCT caller) AS fanin
        ORDER BY fanin DESC, servicio
        """
    )
    items = []
    for row in rows:
        svc = row["servicio"]
        if svc == "CartService" or row["fanin"] == 0:
            continue
        callers = kg.callers_of(svc)
        items.append(_mk(
            f"KG-BR-{svc}", "blast_radius",
            f"¿Qué servicios llaman directamente a {svc} (dependen de él en la topología)?",
            ", ".join(callers), callers,
        ))
    return items


def call_chain_templates(kg: KGClient) -> list[dict]:
    items = []

    for target in ("PaymentService", "EmailService"):
        row = kg.run(
            """
            MATCH (fe {name: "Frontend"})-[:CALLS]->(mid)-[:CALLS]->(t {name: $target})
            RETURN fe.name AS fe, mid.name AS mid, t.name AS t LIMIT 1
            """,
            target=target,
        )
        r = row[0]
        chain = f'{r["fe"]} -> {r["mid"]} -> {r["t"]}'
        items.append(_mk(
            f"KG-CC-Frontend-{target}", "call_chain",
            f"¿Cuál es la ruta de llamadas de Frontend a {target}?",
            chain, [r["fe"], r["mid"], r["t"]],
        ))

    # Frontend -> ShippingService: two independent routes (direct + via Checkout).
    # NOTE: CALLS is one edge per RPC method (constitution gotcha) -- CheckoutService
    # reaches ShippingService via 2 methods (GetQuote, ShipOrder), so the raw path
    # match duplicates by node sequence; DISTINCT on the projected name-list, not the
    # path object, is required to get one row per structurally-distinct route.
    rows = kg.run(
        """
        MATCH p = (fe {name: "Frontend"})-[:CALLS*1..2]->(sh {name: "ShippingService"})
        RETURN DISTINCT [n IN nodes(p) | n.name] AS ruta
        ORDER BY size(ruta)
        """
    )
    chains = [" -> ".join(r["ruta"]) for r in rows]
    items.append(_mk(
        "KG-CC-Frontend-ShippingService-allpaths", "call_chain",
        "¿Cuántas rutas de llamadas distintas existen de Frontend a ShippingService, y cuáles son?",
        " | ".join(chains), ["Frontend", "ShippingService", "CheckoutService"],
    ))

    # CheckoutService -> its leaf callees (services with zero outgoing CALLS).
    # DISTINCT: CheckoutService reaches CartService/ShippingService via >1 RPC
    # method each (parallel CALLS edges), so the raw match repeats those names.
    rows = kg.run(
        """
        MATCH (co {name: "CheckoutService"})-[:CALLS]->(callee)
        WHERE NOT (callee)-[:CALLS]->()
        RETURN DISTINCT callee.name AS callee ORDER BY callee
        """
    )
    leaves = [r["callee"] for r in rows]
    items.append(_mk(
        "KG-CC-CheckoutService-leaves", "call_chain",
        "¿A qué servicios llama CheckoutService que son hojas (sin llamadas salientes propias)?",
        ", ".join(leaves), leaves + ["CheckoutService"],
    ))
    return items


def cross_db_templates(kg: KGClient) -> list[dict]:
    items = []

    # product_id across all three persistence technologies
    rows = kg.run(
        """
        MATCH (db:Database)-[:HAS_TABLE|HAS_SCHEMA|HAS_FIELD]->(x)
        OPTIONAL MATCH (x)-[:HAS_COLUMN|HAS_FIELD]->(y)
        WITH db, x, collect(DISTINCT y.name) AS ys
        WHERE x.name CONTAINS "product" OR "product_id" IN ys OR ANY(n IN ys WHERE n = "id")
        RETURN DISTINCT db.engine AS motor, db.name AS db,
               coalesce(x.name, "") AS contenedor, ys AS campos
        ORDER BY motor
        """
    )
    facts = [
        f'{r["motor"]} ({r["db"]}): {r["contenedor"]} -> {", ".join(r["campos"]) or r["contenedor"]}'
        for r in rows
    ]
    items.append(_mk(
        "KG-DB-product_id-crossdb", "cross_db_traceability",
        "¿En qué bases de datos vive el identificador de producto (product_id) y bajo qué nombre de campo en cada una?",
        " | ".join(facts),
        ["CartService", "CheckoutService", "ProductCatalogService"],
    ))

    # PostgreSQL tables
    rows = kg.run(
        """
        MATCH (svc)-[:OWNS_DB]->(db:Database {engine: "PostgreSQL"})-[:HAS_TABLE]->(t:SchemaTable)
        RETURN svc.name AS svc, db.name AS db, collect(t.name) AS tablas
        """
    )
    r = rows[0]
    items.append(_mk(
        "KG-DB-postgres-tables", "cross_db_traceability",
        f"¿Qué tablas tiene la base de datos PostgreSQL propiedad de {r['svc']}?",
        ", ".join(sorted(r["tablas"])), [r["svc"]],
    ))

    # Redis Cart fields
    rows = kg.run(
        """
        MATCH (svc)-[:OWNS_DB]->(db:Database {engine: "Redis"})-[:HAS_SCHEMA]->(kp:RedisKeyPattern)
        MATCH (kp)-[:HAS_FIELD]->(f:SchemaField)
        RETURN svc.name AS svc, kp.pattern AS pattern, kp.value_proto_type AS tipo,
               collect(f.name) AS campos
        """
    )
    r = rows[0]
    items.append(_mk(
        "KG-DB-redis-cart-fields", "cross_db_traceability",
        f"¿Qué campos tiene el objeto almacenado en Redis por {r['svc']} (patrón de clave {r['pattern']})?",
        ", ".join(sorted(r["campos"])), [r["svc"]],
    ))
    return items


def failure_domain_templates(kg: KGClient) -> list[dict]:
    items = []

    # PostgreSQL failure domain: whoever depends on the owning service
    rows = kg.run(
        """
        MATCH (owner)-[:OWNS_DB]->(db:Database {engine: "PostgreSQL"})
        MATCH (caller)-[:CALLS]->(owner)
        RETURN owner.name AS owner, collect(DISTINCT caller.name) AS callers
        """
    )
    r = rows[0]
    items.append(_mk(
        "KG-FD-postgresql", "failure_domain",
        f"Si la base de datos PostgreSQL de {r['owner']} falla, ¿qué servicios quedan sin poder completar sus operaciones?",
        ", ".join(sorted(r["callers"])), r["callers"] + [r["owner"]],
    ))

    # JSON (product catalog) failure domain
    rows = kg.run(
        """
        MATCH (owner)-[:OWNS_DB]->(db:Database {engine: "JSON"})
        MATCH (caller)-[:CALLS]->(owner)
        RETURN owner.name AS owner, collect(DISTINCT caller.name) AS callers
        """
    )
    r = rows[0]
    items.append(_mk(
        "KG-FD-json", "failure_domain",
        f"Si el archivo JSON que respalda a {r['owner']} falla o se corrompe, ¿qué servicios pierden acceso al catálogo de productos?",
        ", ".join(sorted(r["callers"])), r["callers"] + [r["owner"]],
    ))
    return items


def criticality_fanin_templates(kg: KGClient) -> list[dict]:
    rows = kg.run(
        """
        MATCH (caller)-[:CALLS]->(svc)
        WITH svc.name AS servicio, count(DISTINCT caller) AS fanin
        RETURN servicio, fanin ORDER BY fanin DESC, servicio
        """
    )
    max_fanin = rows[0]["fanin"]
    second = sorted({r["fanin"] for r in rows if r["fanin"] < max_fanin}, reverse=True)[0]
    tied = sorted(r["servicio"] for r in rows if r["fanin"] == second)
    return [_mk(
        "KG-CF-second-place-tie", "criticality_fanin",
        "¿Qué servicios están empatados en el segundo lugar de fan-in (número de servicios que dependen de ellos), y cuántos dependientes tiene cada uno?",
        f"{', '.join(tied)} (cada uno con {second} dependientes)", tied,
    )]


def dependency_depth_templates(kg: KGClient) -> list[dict]:
    # DISTINCT: Frontend reaches ProductCatalogService via 2 RPC methods
    # (ListProducts, GetProduct) -- parallel CALLS edges duplicate the 1-hop match.
    rows = kg.run(
        """
        MATCH p = (fe {name: "Frontend"})-[:CALLS*1..2]->(pc {name: "ProductCatalogService"})
        RETURN DISTINCT [n IN nodes(p) | n.name] AS ruta, size(nodes(p)) - 1 AS saltos
        ORDER BY saltos
        """
    )
    shortest = rows[0]["saltos"]
    alt_routes = [r for r in rows if r["saltos"] > shortest]
    detail = (
        f"{shortest} salto (ruta directa Frontend -> ProductCatalogService); "
        f"{len(alt_routes)} ruta(s) alternativa(s) más largas: "
        + " | ".join(" -> ".join(r["ruta"]) for r in alt_routes)
    )
    return [_mk(
        "KG-DD-Frontend-ProductCatalogService", "dependency_depth",
        "¿Cuál es el camino más corto de Frontend a ProductCatalogService, y existen rutas alternativas más largas?",
        detail, ["Frontend", "ProductCatalogService", "CheckoutService", "RecommendationService"],
    )]


def stateless_templates(kg: KGClient) -> list[dict]:
    has_db = kg.scalar(
        """
        MATCH (svc {name: "AdService"})-[:OWNS_DB|USES_DB]->()
        RETURN count(*) > 0
        """
    )
    reference = (
        "Sí, AdService es completamente stateless -- no tiene ninguna arista "
        "OWNS_DB ni USES_DB en el grafo."
        if not has_db else
        "No, AdService tiene al menos una base de datos asociada en el grafo."
    )
    return [_mk(
        "KG-ST-AdService", "stateless_services",
        "¿Es AdService un servicio stateless? Justifica con la topología del grafo.",
        reference, ["AdService"],
    )]


def kg_template_items(kg: KGClient, vocab: dict[str, str]) -> list[dict]:
    items = v1_kg_benchmark_items(vocab)          # 7 (verbatim)
    items += blast_radius_templates(kg)           # +8 new (9 total incl. v1 Q1)
    items += call_chain_templates(kg)             # +4 new (5 total incl. v1 Q2)
    items += cross_db_templates(kg)                # +3 new (4 total incl. v1 Q3)
    items += failure_domain_templates(kg)         # +2 new (3 total incl. v1 Q4)
    items += criticality_fanin_templates(kg)      # +1 new (2 total incl. v1 Q6)
    items += dependency_depth_templates(kg)       # +1 new (2 total incl. v1 Q5)
    items += stateless_templates(kg)              # +1 new (2 total incl. v1 Q7)
    return items


# --------------------------------------------------------------------------- #
# Block 2 — 10 questions from S1-S5: 5 already-used (v1, verbatim) + 5 newly
# curated second questions (own reference, verified against the KG facts
# gathered while building block 1).
# --------------------------------------------------------------------------- #

CURATED_Q2 = {
    "S1": {
        "reference": (
            "Frontend y CheckoutService. Ambos llaman a CartService.GetCart: "
            "Frontend no puede mostrar ni gestionar el carrito (HTTP 500 en "
            "/cart), y CheckoutService no puede completar PlaceOrder porque "
            "necesita leer los items del carrito antes de cobrar."
        ),
        "expected_services": ["CheckoutService", "Frontend"],
        "blast_applicable": True,
    },
    "S2": {
        "reference": (
            "La columna transaction_id (VARCHAR(128)) de la tabla orders, en "
            "la base de datos PostgreSQL propiedad de CheckoutService. El RPC "
            "PaymentService.Charge devuelve el transaction_id; CheckoutService "
            "lo recibe durante PlaceOrder y lo persiste en la fila de la orden."
        ),
        "expected_services": ["CheckoutService", "PaymentService"],
        "blast_applicable": False,
    },
    "S3": {
        "reference": (
            "Frontend, CheckoutService y RecommendationService: los tres "
            "llaman directamente a ProductCatalogService (ListProducts/"
            "GetProduct) y perderían la capacidad de listar, verificar o "
            "recomendar productos si este se vuelve inaccesible -- es el "
            "servicio con mayor fan-in del sistema (3 dependientes)."
        ),
        "expected_services": ["CheckoutService", "Frontend", "RecommendationService"],
        "blast_applicable": True,
    },
    "S4": {
        "reference": (
            "Solo CheckoutService tiene una dependencia directa hacia "
            "PaymentService y pierde funcionalidad (no puede completar el "
            "paso Charge de PlaceOrder). Frontend se ve afectado indirectamente "
            "porque su endpoint /cart/checkout depende de CheckoutService, "
            "pero el resto de su funcionalidad (navegación, carrito, catálogo) "
            "sigue intacta. La cadena de cascada es Frontend -> "
            "CheckoutService -> PaymentService (2 saltos)."
        ),
        "expected_services": ["CheckoutService"],
        "blast_applicable": True,
    },
    "S5": {
        "reference": (
            "Sí, AdService es completamente stateless -- no tiene ninguna "
            "arista OWNS_DB ni USES_DB en el grafo; no usa ninguna base de "
            "datos ni almacena estado persistente."
        ),
        "expected_services": [],
        "blast_applicable": False,
    },
}


FAULT_TYPE_V1 = {
    "S1": "recurso",  # redis-cart pod killed -- infra/resource down
    "S2": "recurso",  # postgres-checkout CrashLoopBackOff -- infra/resource down
    "S3": "red",      # CPU throttled -> multi-service timeout/latency symptom
    "S4": "recurso",  # paymentservice OOMKilled -- infra/resource down
    "S5": "recurso",  # adservice pod killed -- infra/resource down
}


def s1_s5_items(vocab: dict[str, str]) -> list[dict]:
    v1_items = build_eval_items(vocab)
    q1_items = [it for it in v1_items if it["kind"] == "scenario"]
    for it in q1_items:
        it["task_level"] = "RCA"
        it["fault_type"] = FAULT_TYPE_V1[it["id"]]
        it["gt_source"] = "curado"

    by_id = {sc["scenario_id"]: sc for sc in FAULT_SCENARIOS}
    q2_items = []
    for sid, curated in CURATED_Q2.items():
        sc = by_id[sid]
        q2_items.append({
            "id": f"{sid}-Q2",
            "kind": "scenario",
            "category": sc["scenario_name"],
            "question": sc["evaluation_questions"][1],
            "reference": curated["reference"],
            "expected_services": sorted(curated["expected_services"]),
            "task_level": "localizacion",
            "fault_type": FAULT_TYPE_V1[sid],
            "gt_source": "curado",
            "blast_applicable": curated["blast_applicable"],
        })
    return q1_items + q2_items


# --------------------------------------------------------------------------- #
# Block 3 — 15 questions from S6-S10 (3 each, already curated)
# --------------------------------------------------------------------------- #

FAULT_TYPE_BY_SCENARIO = {
    "S6": "red",       # CPU limit reduction -> latency symptom, no crash
    "S7": "recurso",   # memory limit reduction -> real OOMKilled
    "S8": "codigo",    # env var typo (config bug)
    "S9": "multi",     # two simultaneous independent faults
    "S10": "recurso",  # emailservice scaled to 0 -- infra/resource down
}


def s6_s10_items() -> list[dict]:
    items = []
    for sc in FAULT_SCENARIOS_V2:
        sid = sc["scenario_id"]
        reference = (
            f"Root cause: {sc['ground_truth_rca']}. "
            f"Blast radius: {', '.join(sc['ground_truth_blast_radius']) or '(none)'}."
        )
        for i, q in enumerate(sc["evaluation_questions"], start=1):
            items.append({
                "id": f"{sid}-Q{i}",
                "kind": "scenario",
                "category": sc["scenario_name"],
                "question": q,
                "reference": reference,
                "expected_services": sorted(sc["ground_truth_blast_radius"]),
                "task_level": "RCA" if i == 1 else "localizacion",
                "fault_type": FAULT_TYPE_BY_SCENARIO[sid],
                "gt_source": "curado",
                "blast_applicable": True,
            })
    return items


# --------------------------------------------------------------------------- #
# Block 4 — 4 no-fault controls S0a-S0d (already curated)
# --------------------------------------------------------------------------- #

def control_items() -> list[dict]:
    items = []
    for sc in CONTROL_SCENARIOS:
        items.append({
            "id": sc["scenario_id"],
            "kind": "control",
            "category": sc["scenario_name"],
            "question": sc["evaluation_questions"][0],
            "reference": sc["ground_truth_rca"],
            "expected_services": sorted(sc["ground_truth_blast_radius"]),
            "task_level": "deteccion",
            "fault_type": "ninguno",
            "gt_source": "curado",
            "blast_applicable": False,
        })
    return items


# --------------------------------------------------------------------------- #
# Assembly
# --------------------------------------------------------------------------- #

def build_eval_set_v2() -> dict:
    kg = KGClient()
    vocab = build_service_vocab(kg.service_names())

    kg_items = kg_template_items(kg, vocab)
    scenario_items = s1_s5_items(vocab)
    new_scenario_items = s6_s10_items()
    ctrl_items = control_items()

    kg.close()

    all_items = kg_items + scenario_items + new_scenario_items + ctrl_items
    return {
        "version": "v2",
        "n_total": len(all_items),
        "n_kg_templates": len(kg_items),
        "n_s1_s5": len(scenario_items),
        "n_s6_s10": len(new_scenario_items),
        "n_controls": len(ctrl_items),
        "items": all_items,
    }


def main():
    ap = argparse.ArgumentParser(description="BEN-004 — Benchmark v2 builder")
    ap.add_argument("--dry-run", action="store_true", help="List questions + counts, do not write")
    args = ap.parse_args()

    data = build_eval_set_v2()

    print(
        f"Total: {data['n_total']} "
        f"(KG templates: {data['n_kg_templates']}, "
        f"S1-S5: {data['n_s1_s5']}, S6-S10: {data['n_s6_s10']}, "
        f"controls: {data['n_controls']})",
        file=sys.stderr,
    )
    if args.dry_run:
        for it in data["items"]:
            print(f"[{it['id']}] ({it['kind']}/{it['category']}) {it['question']}")
        return

    OUT_FILE.parent.mkdir(parents=True, exist_ok=True)
    OUT_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Escrito: {OUT_FILE}", file=sys.stderr)


if __name__ == "__main__":
    main()
