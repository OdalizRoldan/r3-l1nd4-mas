"""
BEN-010 — Perturbacion de topologia (spec 004, plan.md §5)
============================================================
Prueba de contaminacion: mide grounding-vs-memoria (el agente razona sobre el
KG activo o recita topologia memorizada de su training data?). Aplica el MISMO
rename_map de `config/system_profile_perturbed.yaml` -- de forma consistente y
textual, no via el perfil (ese solo renombra el KG) -- a los 3 artefactos que
el perfil NO cubre (docs/kg/system_profile_contract.md §5, punto 4):

  1. El subset perturbado de eval_set_v2.json (~19 items: S6-S10 + S0a-S0d,
     los unicos con inyeccion real / logs de escenario -- ver plan.md §5).
  2. Los JSON de escenario/control (S6-S10, S0a-S0d) -- observable_logs,
     ground_truth_*, evaluation_questions, etc.
  3. El corpus RAG completo (proto/k8s/db_schema/topology/fault_log/
     healthy_log) -- una coleccion Chroma nueva 'rag_baseline_perturbed',
     coherente (todo el mundo, no solo los logs de fallo, debe usar los alias).

El KG perturbado en si (Memgraph) NO lo maneja este script: eso es
`config/system_profile_perturbed.yaml` + las 3 fases del pipeline con
`--profile ...--execute` (BEN-011).

Verificacion (CA5 spec 003 / riesgo "fuga del rename" en plan.md §8): 0
ocurrencias de los nombres originales en todo artefacto perturbado escrito.

Usage:
    uv run python agent/perturb_world.py --dry-run   # cuenta + verifica, no escribe
    uv run python agent/perturb_world.py             # escribe los 3 artefactos
    uv run python agent/perturb_world.py --verify-only  # solo la verificacion de fuga
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from kg_pipeline.system_profile import load_profile
from rag_corpus import (
    build_control_log_chunks,
    build_db_schema_chunks,
    build_fault_log_chunks,
    build_fault_log_chunks_v2,
    build_topology_chunks,
    index_chunks,
    parse_manifest_chunks,
    parse_proto_chunks,
)
from rag_corpus.chunk import SCENARIOS_DIR
from rag_corpus.scenarios import (
    CONTROL_SCENARIO_FILENAMES,
    CONTROL_SCENARIOS,
    FAULT_SCENARIOS_V2,
    SCENARIO_FILENAMES,
)

REPO_ROOT = Path(__file__).parent.parent
PERTURBED_PROFILE = REPO_ROOT / "config" / "system_profile_perturbed.yaml"
EVAL_SET_V2 = REPO_ROOT / "experiments" / "eval_set_v2.json"
EVAL_SET_V2_PERTURBED = REPO_ROOT / "experiments" / "eval_set_v2_perturbed.json"
PERTURBED_SCENARIOS_DIR = SCENARIOS_DIR / "perturbed"
COLLECTION_NAME_PERTURBED = "rag_baseline_perturbed"

# Ids del subset perturbado (plan.md §5): los 5 escenarios reales (3 preguntas
# c/u, con o sin sufijo -Q2/-Q3) + los 4 controles = ~19 items.
PERTURBED_SCENARIO_IDS = {"S6", "S7", "S8", "S9", "S10"}
PERTURBED_CONTROL_IDS = {"S0a", "S0b", "S0c", "S0d"}


def _item_in_subset(item_id: str) -> bool:
    base = re.sub(r"-Q\d+$", "", item_id)
    return base in PERTURBED_SCENARIO_IDS or base in PERTURBED_CONTROL_IDS


# --------------------------------------------------------------------------- #
# 1. Surface-form map: el perfil solo renombra el nombre canonico (PascalCase);
#    los logs curados tambien usan la forma k8s (minuscula) y 2 hostnames de
#    infraestructura ligados 1:1 a un servicio renombrado. Sin esto, el mundo
#    perturbado "se fuga" (redis-cart seguiria delatando a CartService).
# --------------------------------------------------------------------------- #

_INFRA_MAP = {
    "redis-cart": "ledger-cache",
    "postgres-checkout": "gateway-db",
}


def build_surface_map() -> dict[str, str]:
    prof = load_profile(PERTURBED_PROFILE)
    surface: dict[str, str] = {}
    for orig, alias in prof.rename_map.items():
        surface[orig] = alias                      # PascalCase: CartService
        surface[orig.lower()] = alias.lower()       # k8s host:   cartservice
    surface.update(_INFRA_MAP)
    return surface


def rename_text(text: str, surface_map: dict[str, str]) -> str:
    if not isinstance(text, str):
        return text
    for orig in sorted(surface_map, key=len, reverse=True):
        text = text.replace(orig, surface_map[orig])
    return text


def rename_value(value, surface_map: dict[str, str]):
    """Recursively rename strings inside dicts/lists (JSON-shaped values)."""
    if isinstance(value, str):
        return rename_text(value, surface_map)
    if isinstance(value, list):
        return [rename_value(v, surface_map) for v in value]
    if isinstance(value, dict):
        return {k: rename_value(v, surface_map) for k, v in value.items()}
    return value


# --------------------------------------------------------------------------- #
# 2. Subset perturbado de eval_set_v2.json (~19 items)
# --------------------------------------------------------------------------- #

def perturb_eval_subset(surface_map: dict[str, str]) -> list[dict]:
    data = json.loads(EVAL_SET_V2.read_text(encoding="utf-8"))
    subset = [it for it in data["items"] if _item_in_subset(it["id"])]
    perturbed = [rename_value(it, surface_map) for it in subset]
    return perturbed


# --------------------------------------------------------------------------- #
# 3. JSON de escenario/control (S6-S10, S0a-S0d)
# --------------------------------------------------------------------------- #

def perturb_scenario_jsons(surface_map: dict[str, str]) -> dict[str, dict]:
    out = {}
    for sc in FAULT_SCENARIOS_V2:
        sid = sc["scenario_id"]
        out[SCENARIO_FILENAMES[sid]] = rename_value(sc, surface_map)
    for sc in CONTROL_SCENARIOS:
        sid = sc["scenario_id"]
        out[CONTROL_SCENARIO_FILENAMES[sid]] = rename_value(sc, surface_map)
    return out


# --------------------------------------------------------------------------- #
# 4. Corpus RAG completo perturbado (coherente: todo el mundo, no solo fallos)
# --------------------------------------------------------------------------- #

def perturb_corpus_chunks(surface_map: dict[str, str]) -> list:
    groups = {
        "proto":        parse_proto_chunks(),
        "k8s":          parse_manifest_chunks(),
        "db_schema":    build_db_schema_chunks(),
        "topology":     build_topology_chunks(),
        "fault_log":    build_fault_log_chunks(),        # S1-S5
        "fault_log_v2": build_fault_log_chunks_v2(),      # S6-S10
        "healthy_log":  build_control_log_chunks(),       # S0a-S0d
    }
    chunks = [c for grp in groups.values() for c in grp]
    for c in chunks:
        c.text = rename_text(c.text, surface_map)
    return chunks


# --------------------------------------------------------------------------- #
# 5. Verificacion de fuga (CA5): 0 ocurrencias de nombres originales
# --------------------------------------------------------------------------- #

def verify_no_leaks(surface_map: dict[str, str], eval_items: list[dict],
                     scenario_jsons: dict[str, dict], chunks: list) -> list[str]:
    originals = [o for o in surface_map if o[0].isupper() or "-" in o]  # PascalCase + infra hosts
    leaks = []

    def scan(label: str, text: str):
        for orig in originals:
            if orig in text:
                leaks.append(f"{label}: '{orig}' encontrado")

    for it in eval_items:
        scan(f"eval[{it['id']}]", json.dumps(it, ensure_ascii=False))
    for fname, data in scenario_jsons.items():
        scan(f"scenario[{fname}]", json.dumps(data, ensure_ascii=False))
    for c in chunks:
        scan(f"chunk[{c.id}]", c.text)
    return leaks


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def main() -> None:
    ap = argparse.ArgumentParser(description="BEN-010 — Perturbacion de topologia")
    ap.add_argument("--dry-run", action="store_true",
                     help="Genera todo en memoria, verifica fugas, no escribe nada")
    ap.add_argument("--verify-only", action="store_true",
                     help="Solo corre la verificacion de fugas sobre lo ya escrito")
    ap.add_argument("--model", default="nomic-embed-text", help="Ollama embedding model")
    args = ap.parse_args()

    surface_map = build_surface_map()
    print(f"Surface map ({len(surface_map)} entradas): {surface_map}", file=sys.stderr)

    eval_items = perturb_eval_subset(surface_map)
    scenario_jsons = perturb_scenario_jsons(surface_map)
    chunks = perturb_corpus_chunks(surface_map)

    print(f"\nSubset de eval perturbado: {len(eval_items)} items "
          f"(esperado ~19: 15 de S6-S10 + 4 de S0a-S0d)", file=sys.stderr)
    print(f"JSON de escenario/control perturbados: {len(scenario_jsons)} "
          f"(esperado 9: S6-S10 + S0a-S0d)", file=sys.stderr)
    print(f"Chunks de corpus perturbados: {len(chunks)}", file=sys.stderr)

    leaks = verify_no_leaks(surface_map, eval_items, scenario_jsons, chunks)
    if leaks:
        print(f"\n[FAIL] {len(leaks)} fuga(s) de nombres originales:", file=sys.stderr)
        for l in leaks[:30]:
            print(f"  - {l}", file=sys.stderr)
        sys.exit(1)
    print("\n[OK] 0 ocurrencias de nombres originales en el mundo perturbado "
          "(CA5).", file=sys.stderr)

    if args.verify_only:
        return
    if args.dry_run:
        print("\n--dry-run: nada escrito.", file=sys.stderr)
        return

    EVAL_SET_V2_PERTURBED.write_text(
        json.dumps({"version": "v2-perturbed", "n_total": len(eval_items),
                    "rename_map": surface_map, "items": eval_items},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"\n[OK] escrito {EVAL_SET_V2_PERTURBED}", file=sys.stderr)

    PERTURBED_SCENARIOS_DIR.mkdir(parents=True, exist_ok=True)
    for fname, data in scenario_jsons.items():
        (PERTURBED_SCENARIOS_DIR / fname).write_text(
            json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] {len(scenario_jsons)} JSON de escenario/control -> "
          f"{PERTURBED_SCENARIOS_DIR}", file=sys.stderr)

    print(f"\nIndexando {len(chunks)} chunks en '{COLLECTION_NAME_PERTURBED}'...",
          file=sys.stderr)
    index_chunks(chunks, args.model, reset=True, collection_name=COLLECTION_NAME_PERTURBED)
    print("\n[OK] Mundo perturbado completo. Pendiente (BEN-011, manual): "
          "poblar Memgraph con config/system_profile_perturbed.yaml --execute.",
          file=sys.stderr)


if __name__ == "__main__":
    main()
