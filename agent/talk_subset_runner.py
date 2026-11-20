"""
Mini-replica para la charla AWS (spec 006): 5 consultas x 1 rep, modelo parametrizable
=====================================================================================
Corre el MAS completo sobre un subconjunto fijo del benchmark v2 -- una consulta RCA por
categoria de fallo (recurso, red, codigo, multi) mas un control sano -- y guarda las
metricas por consulta en CSV (para la slide) y el detalle completo en JSON.

El scoring es EXACTAMENTE el del runner de la tesis (`mas_eval_item`: mismo detector de
alucinaciones, mismo juez, mismo blast radius); solo cambia el subconjunto y la salida.
Con n=5 y 1 rep esto es una OBSERVACION, no evidencia estadistica: no se mezcla con los
numeros congelados del benchmark (56 x 3).

Salida: experiments/talk_subset/subset__<provider>-<model>.{csv,json}. Nunca toca los
artefactos congelados `mas_results*.json`.

Uso:
    uv run python agent/talk_subset_runner.py                                   # provider activo (Sonnet 4.6)
    uv run python agent/talk_subset_runner.py --provider local --model openai/gpt-oss-120b
    uv run python agent/talk_subset_runner.py --provider local --model Qwen/Qwen3.8-27B
    uv run python agent/talk_subset_runner.py --provider bedrock --model us.amazon.nova-pro-v1:0
    uv run python agent/talk_subset_runner.py --no-judge                         # sin juez (rapido)
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from datetime import datetime
from pathlib import Path

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

from rag_eval_runner import EVAL_SET_V2

from mas_eval_runner import DEFAULT_JUDGE_PROVIDER, mas_eval_item
from rag_agent.config import load_llm_config
from rag_agent.kg_client import KGClient, build_service_vocab
from rag_agent.llm import create_llm_from_config

from mas.agent import MasAgent

REPO_ROOT = Path(__file__).parent.parent
OUT_DIR = REPO_ROOT / "experiments" / "talk_subset"

# Una consulta RCA por categoria de fallo del benchmark v2 + un control sano.
SUBSET = [
    ("S4", "recurso"),     # PaymentService caido (el falso positivo redis-cart del RAG)
    ("S6-Q1", "red"),      # CurrencyService degradado por latencia
    ("S8-Q1", "codigo"),   # typo de configuracion en CheckoutService
    ("S9-Q1", "multi"),    # dos fallos independientes simultaneos
    ("S0a", "ninguno"),    # control sano: CartService/Redis sin fallo
]

CSV_FIELDS = [
    "provider", "model", "id", "category", "kind", "rca_correct", "control_fp",
    "n_claims", "n_verified", "n_hallucinated", "n_unknown_entity", "blast_f1",
    "cf_verdict", "specialists", "n_tool_calls", "latency_s", "input_tokens",
    "output_tokens", "judge_score",
]


def to_row(provider: str, model: str, category: str, item: dict) -> dict:
    rep = item["reps"][0]
    halluc, judge = rep["hallucination"], rep["judge"]
    rca = judge.get("root_cause_correct") if judge else None
    is_control = item["kind"] == "control"
    return {
        "provider": provider,
        "model": model,
        "id": item["id"],
        "category": category,
        "kind": item["kind"],
        "rca_correct": rca,
        # En un control sano, "root_cause_correct=False" significa que el sistema
        # declaro un fallo que no existe (falso positivo).
        "control_fp": (rca is False) if is_control and rca is not None else "",
        "n_claims": halluc["n_claims"],
        "n_verified": halluc["n_verified"],
        "n_hallucinated": halluc["n_hallucinated"],
        "n_unknown_entity": halluc["n_unknown_entity"],
        "blast_f1": round(rep["blast_radius"]["f1"], 3) if item["blast_applicable"] else "",
        "cf_verdict": rep["counterfactual"] or "",
        "specialists": "+".join(rep["specialists"]),
        "n_tool_calls": rep["n_tool_calls"],
        "latency_s": round(rep["latency_ms"] / 1000.0, 1),
        "input_tokens": rep["input_tokens"],
        "output_tokens": rep["output_tokens"],
        "judge_score": judge.get("score", "") if judge else "",
    }


def main() -> None:
    p = argparse.ArgumentParser(description="Mini-replica de la charla AWS (5 consultas x 1)")
    p.add_argument("--provider", default=None, help="Override del provider (anthropic|bedrock|local|...)")
    p.add_argument("--model", default=None, help="Override del modelId")
    p.add_argument("--no-judge", action="store_true", help="Omitir el juez LLM")
    p.add_argument("--judge-provider", default=DEFAULT_JUDGE_PROVIDER)
    p.add_argument("--judge-model", default=None)
    p.add_argument("--only", default=None, help="IDs separados por coma (p.ej. S4,S0a)")
    args = p.parse_args()

    kg = KGClient()
    if not kg.service_names():
        print("[FAIL] KG vacio en Memgraph (bolt :7687): levanta infrastructure/memgraph/.",
              file=sys.stderr)
        kg.close()
        sys.exit(1)
    vocab = build_service_vocab(kg.service_names())

    by_id = {i["id"]: i for i in json.loads(EVAL_SET_V2.read_text(encoding="utf-8"))["items"]}
    wanted = set(args.only.split(",")) if args.only else None
    subset = [(sid, cat) for sid, cat in SUBSET if not wanted or sid in wanted]

    sut_cfg = load_llm_config(provider_override=args.provider, model_override=args.model,
                              verbose=True)
    mas = MasAgent(cfg=sut_cfg, verbose=True)

    use_judge = not args.no_judge
    judge_cfg = load_llm_config(provider_override=args.judge_provider,
                                model_override=args.judge_model, verbose=False)
    judge_cfg.setdefault("request_timeout", 60.0)
    judge_cfg.setdefault("max_retries", 2)
    judge_llm = create_llm_from_config(judge_cfg)
    print(f"SUT: MAS full {mas.provider}/{mas.model}  |  Judge: "
          f"{judge_cfg['provider']}/{judge_cfg['resolved_model']}", file=sys.stderr)

    results, rows = [], []
    for n, (sid, cat) in enumerate(subset, 1):
        item = by_id[sid]
        print(f"\n[{n}/{len(subset)}] {sid} ({cat}) -- {item['question'][:70]}", file=sys.stderr)
        r = mas_eval_item(item, mas, judge_llm, kg, vocab, reps=1, use_judge=use_judge)
        results.append(r)
        rows.append(to_row(mas.provider, mas.model, cat, r))
    kg.close()

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stem = "subset__" + re.sub(r"[^A-Za-z0-9._-]+", "-", f"{mas.provider}-{mas.model}")
    csv_path, json_path = OUT_DIR / f"{stem}.csv", OUT_DIR / f"{stem}.json"
    with csv_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=CSV_FIELDS)
        w.writeheader()
        w.writerows(rows)
    meta = {
        "timestamp": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "system": "mas-kg (full)", "provider": mas.provider, "model": mas.model,
        "reps": 1, "subset": [s for s, _ in subset],
        "judge_provider": judge_cfg["provider"] if use_judge else None,
        "judge_model": judge_cfg["resolved_model"] if use_judge else None,
        "note": "Observacion n=5 x 1 rep para la charla; no comparable estadisticamente "
                "con los resultados congelados (56 x 3).",
    }
    json_path.write_text(json.dumps({"meta": meta, "rows": rows, "results": results},
                                    ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n[OK] CSV -> {csv_path}\n[OK] JSON -> {json_path}", file=sys.stderr)
    for r in rows:
        print(f"  {r['id']:<6} {r['category']:<8} rca={r['rca_correct']!s:<5} "
              f"halluc={r['n_hallucinated']}/{r['n_claims']} cf={r['cf_verdict'] or '-':<9} "
              f"{r['latency_s']}s", file=sys.stderr)


if __name__ == "__main__":
    main()
