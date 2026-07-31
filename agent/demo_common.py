"""Utilidades compartidas entre `agent/demo_ui.py` y `agent/record_demo_traces.py`.

No modifica ningun archivo del core congelado (agent/mas/, agent/rag_agent/) --
`run_reps()` solo LLAMA a `RagBaselineAgent`/`MasAgent` y a las funciones de scoring
ya existentes (`rag_agent/evaluation.py`, `rag_eval_runner._aggregate`) -- el mismo
instrumento de medicion que corrio la evaluacion real de la tesis (spec 004), no una
aproximacion nueva. Tambien lee `experiments/comparison_v2.json` (post-procesado,
RNF4) para la nota de contexto agregado.
"""

from __future__ import annotations

import json
from pathlib import Path

import pandas as pd
import requests

REPO_ROOT = Path(__file__).resolve().parent.parent
TRACES_DIR = REPO_ROOT / "experiments" / "demo_traces"
COMPARISON_V2_PATH = REPO_ROOT / "experiments" / "comparison_v2.json"

DEFAULT_JUDGE_PROVIDER = "deepseek"
OLLAMA_BASE_URL = "http://localhost:11434"


def check_ollama_ready(base_url: str = OLLAMA_BASE_URL, model: str | None = None) -> tuple[bool, str]:
    """Verifica que Ollama este arriba y tenga el modelo de embeddings
    descargado -- el RAG baseline lo llama para embeber cada query
    (`rag_corpus/embeddings.py:OllamaEmbeddingFunction`, separado del LLM de
    generacion). Sin esto, Ollama caido revienta con un ConnectionError crudo
    varias capas abajo (visto en sesion real, 15-jul-2026) en vez de un error
    accionable en la UI -- llamar ANTES de correr en vivo, no dejar que
    truene dentro del hilo de `run_reps`."""
    if model is None:
        from rag_agent.config import DEFAULT_EMBED_MODEL
        model = DEFAULT_EMBED_MODEL

    try:
        resp = requests.get(f"{base_url}/api/tags", timeout=2)
        resp.raise_for_status()
    except requests.exceptions.RequestException:
        return False, (
            f"Ollama no responde en {base_url}. El RAG baseline necesita Ollama "
            "corriendo para embeber las consultas (modelo de embeddings, "
            "independiente del LLM de generación). Arráncalo con `ollama serve` "
            "o abre la app de Ollama, y vuelve a intentar."
        )

    names = [m.get("name", "") for m in resp.json().get("models", [])]
    if not any(n.split(":")[0] == model for n in names):
        return False, (
            f"Ollama está corriendo pero el modelo de embeddings '{model}' no "
            f"está descargado. Corre `ollama pull {model}` y vuelve a intentar."
        )
    return True, ""

# --------------------------------------------------------------------------- #
# Singletons perezosos (funcionan tanto desde Streamlit como desde un script
# plano -- record_demo_traces.py no tiene runtime de Streamlit, por eso NO se
# usa st.cache_resource aqui).
# --------------------------------------------------------------------------- #

_JUDGE_LLM = None
_KG = None
_VOCAB: dict[str, str] | None = None


def get_judge_llm():
    global _JUDGE_LLM
    if _JUDGE_LLM is None:
        from rag_agent.config import load_llm_config
        from rag_agent.llm import create_llm_from_config
        cfg = load_llm_config(provider_override=DEFAULT_JUDGE_PROVIDER, verbose=False)
        cfg.setdefault("request_timeout", 60.0)
        cfg.setdefault("max_retries", 2)
        _JUDGE_LLM = create_llm_from_config(cfg)
    return _JUDGE_LLM


def get_kg():
    global _KG
    if _KG is None:
        from rag_agent.kg_client import KGClient
        _KG = KGClient()
    return _KG


def get_vocab() -> dict[str, str]:
    global _VOCAB
    if _VOCAB is None:
        from rag_agent.kg_client import build_service_vocab
        _VOCAB = build_service_vocab(get_kg().service_names())
    return _VOCAB


# --------------------------------------------------------------------------- #
# Scoring en vivo -- reusa mas_eval_item()/eval_item() tal cual (mismo pipeline
# que produjo los resultados de la tesis), corriendo N repeticiones reales.
# --------------------------------------------------------------------------- #

def run_reps(system: str, question: str, scenario_id: str | None = None,
             reference: str | None = None, expected_services: list[str] | None = None,
             collection: str | None = None, reps: int = 3,
             progress_queue=None) -> dict:
    """`system`: 'rag' | 'mas'. Corre `reps` repeticiones reales, con el MISMO
    scoring que `agent/mas_eval_runner.py:mas_eval_item` / `agent/rag_eval_runner.py:
    eval_item` -- detect_hallucination + blast_radius_metrics siempre (deterministas,
    sin costo de LLM aparte de la extraccion de claims); judge_rca SOLO si hay
    `reference` (requiere ground truth) -> si no, el reporte queda `partial=True`
    (sin score/RCA-hit, solo alucinacion + latencia/tokens).

    `progress_queue`, si se da, recibe `(system, rep_index_1based, reps)` despues de
    cada repeticion -- es un `queue.Queue` normal (thread-safe), sin llamadas a
    Streamlit aqui dentro: esta funcion corre en un hilo de trabajo cuando la UI la
    lanza en paralelo para RAG y MAS."""
    from rag_agent.evaluation import blast_radius_metrics, detect_hallucination, judge_rca

    from rag_eval_runner import _aggregate

    judge_llm = get_judge_llm()
    kg = get_kg()
    vocab = get_vocab()
    has_reference = bool(reference)
    expected = expected_services or []

    if system == "rag":
        from rag_agent import RagBaselineAgent
        agent = RagBaselineAgent(collection=collection, verbose=False)
    else:
        from mas.agent import MasAgent
        agent = MasAgent(verbose=False)

    reps_out: list[dict] = []
    for r in range(reps):
        res = agent.diagnose(question, scenario_id=scenario_id)
        answer = res.answer

        halluc = detect_hallucination(judge_llm, kg, vocab, answer)
        blast = blast_radius_metrics(halluc["claimed_blast"], expected)

        rep_record: dict = {
            "rep": r + 1,
            "answer": answer,
            "latency_ms": round(res.latency_ms, 1),
            "input_tokens": res.input_tokens,
            "output_tokens": res.output_tokens,
            "hallucination": halluc,
            "blast_radius": blast,
        }
        if system == "rag":
            rep_record["retrieved_chunks"] = [
                {"id": c.id, "distance": round(c.distance, 4), "text": c.text,
                 "metadata": c.metadata}
                for c in res.retrieved_chunks
            ]
        else:
            cf = [f for f in res.evidence if f["agent"] == "counterfactual"]
            rep_record["n_tool_calls"] = res.n_tool_calls
            rep_record["evidence"] = res.evidence
            rep_record["counterfactual"] = cf[-1]["edges_cited"][0]["verdict"] if cf else None
            rep_record["specialists"] = sorted(
                {f["agent"] for f in res.evidence} & {"topology", "logs", "persistence"})

        if has_reference:
            rep_record["judge"] = judge_rca(judge_llm, question, answer, reference)

        reps_out.append(rep_record)
        if progress_queue is not None:
            progress_queue.put((system, r + 1, reps))

    return {
        "system": system,
        "question": question,
        "scenario_id": scenario_id,
        "reference": reference or "",
        "expected_services": expected,
        "partial": not has_reference,
        "reps": reps_out,
        "aggregate": _aggregate(reps_out, use_judge=has_reference),
    }


def comparison_bar_df(rag_agg: dict, mas_agg: dict, spec: list[tuple[str, str]]) -> pd.DataFrame:
    """`spec`: [(clave_en_aggregate, etiqueta_para_mostrar), ...] -> DataFrame
    indexado por etiqueta, columnas RAG/MAS-KG, listo para `st.bar_chart`."""
    rows = {label: {"RAG": rag_agg.get(key, 0.0), "MAS-KG": mas_agg.get(key, 0.0)}
            for key, label in spec}
    return pd.DataFrame(rows).T


# Precio Claude Sonnet 4.6 (claude-sonnet-4-6), USD por 1M tokens, API estandar
# (no batch, no cache) -- mismo modelo que corre ambos sistemas (invariante de
# fairness). Fuente: platform.claude.com/docs/en/pricing.
_SONNET_4_6_PRICE_PER_M_USD = {"input": 3.00, "output": 15.00}


def estimate_cost_usd(input_tokens: float, output_tokens: float) -> float:
    p = _SONNET_4_6_PRICE_PER_M_USD
    return (input_tokens * p["input"] + output_tokens * p["output"]) / 1_000_000


def extra_metrics(record: dict) -> dict:
    """Metricas que `_aggregate()` (rag_eval_runner.py) no calcula: tokens de
    entrada, costo estimado (USD, precios de Sonnet 4.6) y Majority@N / Pass@N
    (EoG) sobre las N repeticiones de ESTA consulta puntual -- no el agregado
    n=56."""
    reps = record["reps"]
    n = len(reps)
    in_mean = (sum(r["input_tokens"] for r in reps) / n) if n else 0.0
    out_mean = record["aggregate"].get("output_tokens_mean", 0.0)
    hits = round(record["aggregate"].get("root_cause_hit_rate", 0.0) * n)
    return {
        "n_reps": n,
        "input_tokens_mean": in_mean,
        "cost_usd_mean": estimate_cost_usd(in_mean, out_mean),
        "rca_hits": hits,
        "majority": hits >= (n // 2 + 1) if n else False,
        "passed": hits >= 1 if n else False,
    }


def load_trace(scenario_key: str, kind: str) -> dict | None:
    """kind: 'rag' | 'mas'."""
    path = TRACES_DIR / f"{scenario_key}__{kind}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def load_comparison() -> dict | None:
    if not COMPARISON_V2_PATH.exists():
        return None
    return json.loads(COMPARISON_V2_PATH.read_text(encoding="utf-8"))


def agg_context_lines(sc, cmp: dict) -> list[str]:
    """Lineas de contexto agregado (n=56 / n=19) para el escenario `sc`,
    leidas en vivo de comparison_v2.json -- ver agent/demo_scenarios.py para
    el mapeo agg_kind/agg_key por escenario."""
    lines: list[str] = []

    if sc.agg_kind == "global":
        m = cmp["rag_vs_mas"]["metrics"]
        sm, rc, ug = m["score_mean"], m["root_cause_hit"], m["ungrounded_rate_mean"]
        lines.append(
            f"Score juez (n={sm['n']}): RAG {sm['ref_mean']:.2f} vs "
            f"MAS-KG {sm['sys_mean']:.2f} (Wilcoxon p={sm['wilcoxon_p']:.4f})")
        lines.append(
            f"Acierto de causa raíz (n={rc['n']}): RAG {rc['ref_hits']}/{rc['n']} vs "
            f"MAS-KG {rc['sys_hits']}/{rc['n']} (McNemar p={rc['mcnemar_p']:.4f})")
        lines.append(
            f"Sin grounding / alucinación: RAG {ug['ref_mean']:.1%} vs "
            f"MAS-KG {ug['sys_mean']:.1%}")

    elif sc.agg_kind == "fault_type":
        r = cmp["breakdown_by_fault_type"]["rag"][sc.agg_key]
        m = cmp["breakdown_by_fault_type"]["mas"][sc.agg_key]
        lines.append(
            f"Categoría de fallo '{sc.agg_key}' (n={r['n']}): score medio "
            f"RAG {r['score_mean']:.2f} vs MAS-KG {m['score_mean']:.2f}")
        lines.append(
            f"Acierto de causa raíz: RAG {r['root_cause_hit_rate_mean']:.0%} vs "
            f"MAS-KG {m['root_cause_hit_rate_mean']:.0%}")

    elif sc.agg_kind == "fp_controls":
        fp = cmp["fp_rate_controls"]
        lines.append(
            f"Controles sin fallo S0a-S0d ({fp['rag']['n_reps']} repeticiones c/u): "
            f"tasa de falso positivo RAG {fp['rag']['false_positive_rate']:.0%} vs "
            f"MAS-KG {fp['mas']['false_positive_rate']:.0%}")
        lines.append("Ningún sistema declaró correctamente 'sin fallo' en ninguna repetición.")

    elif sc.agg_kind == "perturbation":
        pert = cmp["perturbation_delta"]
        ug_r = pert["rag"]["metrics"]["ungrounded_rate_mean"]
        ug_m = pert["mas"]["metrics"]["ungrounded_rate_mean"]
        lines.append(
            f"Alucinación base->perturbado (n={ug_r['n']} c/u): "
            f"RAG {ug_r['ref_mean']:.1%}->{ug_r['sys_mean']:.1%} "
            f"(p={ug_r['wilcoxon_p']:.4f}); "
            f"MAS-KG {ug_m['ref_mean']:.1%}->{ug_m['sys_mean']:.1%} "
            f"(p={ug_m['wilcoxon_p']:.4f})")
        lines.append(
            "Ningún sistema colapsa en score o causa raíz bajo perturbación -- "
            "el efecto es sobre grounding y costo (ver docs/tfg/robustez_v2.md §Z.5).")

    return lines
