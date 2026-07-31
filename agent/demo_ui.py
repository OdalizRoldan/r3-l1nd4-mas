"""Demo UI para la defensa de tesis -- RAG (baseline) vs MAS-KG (propuesta).

Uso:
    uv run streamlit run agent/demo_ui.py

Tema (blanco + rojo/guindo) definido en `.streamlit/config.toml`. Barra lateral
tipo ChatGPT: historial de consultas (cada una un "chat" clickeable) + acceso a
los resultados del benchmark completo (n=56, figuras ya generadas). Cada
consulta (un escenario curado A-D o una pregunta libre) corre 3 repeticiones
reales por sistema con el MISMO scoring que la evaluación real
(`demo_common.run_reps`, que reusa `detect_hallucination`/`blast_radius_metrics`/
`judge_rca`/`_aggregate` de `rag_agent/evaluation.py` y `rag_eval_runner.py`) --
en vivo (~3-5 min, RAG y MAS en paralelo) o desde una grabación pre-calculada
(`experiments/demo_traces/`, generadas por `agent/record_demo_traces.py`). El
escenario D (grafo perturbado) es SIEMPRE grabado -- ver la nota en
`demo_scenarios.SCENARIOS["D"]`.

Cero cambios en agent/mas/ ni agent/rag_agent/ (core congelado, RNF2).
"""

from __future__ import annotations

import concurrent.futures
import datetime as dt
import html
import queue

import pandas as pd
import streamlit as st

from demo_common import (
    REPO_ROOT, agg_context_lines, check_ollama_ready, comparison_bar_df, extra_metrics,
    load_comparison, load_trace, run_reps,
)
from demo_scenarios import DemoScenario, ORDER, SCENARIOS

st.set_page_config(page_title="MAS-KG vs RAG -- demo de defensa", layout="wide")

_SERIF = "Georgia, 'Times New Roman', 'Noto Serif', serif"

_CSS = f"""
<style>
h1, h2, h3, .demo-banner b, .composer-title, .query-ref-text {{
    font-family: {_SERIF};
}}

.demo-banner {{
    background: linear-gradient(90deg, #B0202E 0%, #6E1423 100%);
    color: #FFFFFF; padding: 12px 20px; border-radius: 10px; margin-bottom: 14px;
}}
.demo-banner b {{ font-size: 1.15rem; }}
.demo-banner span {{ opacity: .85; font-size: .85rem; }}

.composer-title {{ font-size: 1.25rem; font-weight: 700; color: #6E1423; margin-bottom: 4px; }}

.query-ref {{
    background: linear-gradient(90deg, #FCEFC7 0%, #F7ECEC 100%);
    border-left: 5px solid #B0202E; border-radius: 0 10px 10px 0;
    padding: 12px 18px; margin: 6px 0 20px 0;
    position: sticky; top: 0; z-index: 999;
}}
.query-ref-label {{
    text-transform: uppercase; letter-spacing: .06em; font-size: .7rem;
    color: #6E1423; font-weight: 700;
}}
.query-ref-text {{ font-size: 1.1rem; color: #241C1C; font-weight: 600; }}

.badge {{
    display: inline-block; padding: 2px 10px; border-radius: 999px;
    font-size: .75rem; font-weight: 600; letter-spacing: .02em;
}}
.badge-type {{ background: #FCEFC7; color: #7A5B00; }}

.rag-node {{ text-align: center; margin-bottom: 10px; }}
.rag-agent-box {{
    display: inline-block; background: #EDE7E3; border: 1px solid #D8CFC9;
    border-radius: 999px; padding: 8px 18px; font-weight: 600; color: #5A4F4A;
}}
.rag-arrow {{ color: #B0A89F; font-size: 1.3rem; margin: 2px 0; }}
.rag-db {{
    display: inline-block; background: #F7ECEC; border: 2px solid #B0202E;
    border-radius: 14px 14px 6px 6px; padding: 8px 18px; font-weight: 600;
    color: #6E1423;
}}

.tree-wrap {{ overflow-x: auto; padding-bottom: 4px; }}
.tree-root-wrap {{ text-align: center; position: relative; padding-bottom: 18px; }}
.tree-root {{
    display: inline-block; background: #6E1423; color: #fff; border-radius: 10px;
    padding: 8px 18px; font-weight: 700; font-size: .9rem; position: relative;
}}
.tree-root-wrap::after {{
    content: ""; position: absolute; left: 50%; bottom: 0; width: 2px; height: 18px;
    background: #6E1423; transform: translateX(-50%);
}}
.tree-row {{
    display: flex; flex-wrap: wrap; justify-content: center; gap: 14px;
    padding-top: 18px; border-top: 2px solid #6E1423; margin: 0 8px;
}}
.tree-branch {{
    display: flex; flex-direction: column; align-items: center;
    flex: 0 1 150px; min-width: 130px; max-width: 170px; position: relative;
    padding-top: 14px;
}}
.tree-branch::before {{
    content: ""; position: absolute; top: 0; left: 50%; width: 2px; height: 14px;
    background: #6E1423; transform: translateX(-50%);
}}
.tree-node {{
    background: #F7ECEC; border: 1px solid #E3C9CB; border-radius: 8px;
    padding: 8px 10px; font-size: .82rem; font-weight: 700; color: #6E1423;
    width: 100%; box-sizing: border-box; text-align: center;
}}
.tree-leaves {{ display: flex; flex-wrap: wrap; gap: 5px; justify-content: center; margin-top: 10px; }}
.tree-leaf {{
    background: #6E1423; color: #FFFFFF; border-radius: 6px;
    padding: 4px 9px; font-size: .72rem; font-weight: 700; font-family: monospace;
}}
.tree-leaf-empty {{
    background: #EDE7E3; color: #7A6F68; border-radius: 6px;
    padding: 4px 9px; font-size: .7rem; font-style: italic;
}}
.cf-confirmed {{ color: #2E7D32; font-weight: 700; }}
.cf-rejected {{ color: #B0202E; font-weight: 700; }}

table {{ font-size: .95rem !important; }}
</style>
"""
st.html(_CSS)


# --------------------------------------------------------------------------- #
# Estado de sesión
# --------------------------------------------------------------------------- #

if "history" not in st.session_state:
    st.session_state.history = []
if "active_view" not in st.session_state:
    st.session_state.active_view = None  # None | "benchmark" | ("chat", idx)


# --------------------------------------------------------------------------- #
# Ejecución (vivo, en paralelo; o grabado)
# --------------------------------------------------------------------------- #

def run_live_both(question: str, scenario_id: str | None, reference: str | None,
                   expected_services: list[str] | None, collection: str | None) -> dict:
    q: queue.Queue = queue.Queue()
    with st.status("Ejecutando 3 repeticiones reales (RAG y MAS-KG en paralelo)...",
                   expanded=True) as status:
        with concurrent.futures.ThreadPoolExecutor(max_workers=2) as ex:
            fut_rag = ex.submit(run_reps, "rag", question, scenario_id=scenario_id,
                                 reference=reference, expected_services=expected_services,
                                 collection=collection, reps=3, progress_queue=q)
            fut_mas = ex.submit(run_reps, "mas", question, scenario_id=scenario_id,
                                 reference=reference, expected_services=expected_services,
                                 reps=3, progress_queue=q)
            while not (fut_rag.done() and fut_mas.done()):
                try:
                    system, rep_i, reps_n = q.get(timeout=0.5)
                    status.write(f"[{system.upper()}] repetición {rep_i}/{reps_n} completada")
                except queue.Empty:
                    continue
            rag_record = fut_rag.result()
            mas_record = fut_mas.result()
        status.update(label="Listo", state="complete")
    return {"rag": rag_record, "mas": mas_record}


def _is_valid_record(record: dict | None) -> bool:
    """Descarta grabaciones del esquema viejo (pre-rediseño, sin `reps`/`aggregate`
    -- ver `run_reps` en demo_common.py) para no romper el render con un KeyError."""
    return bool(record) and "aggregate" in record and "reps" in record


def run_recorded_both(scenario_key: str) -> dict | None:
    rag_record = load_trace(scenario_key, "rag")
    mas_record = load_trace(scenario_key, "mas")
    if not _is_valid_record(rag_record) or not _is_valid_record(mas_record):
        return None
    return {"rag": rag_record, "mas": mas_record}


def execute(sc: DemoScenario | None, question: str, mode: str) -> None:
    if sc is not None:
        scenario_id, reference, expected, collection = (
            sc.scenario_id, sc.reference, sc.expected_services, sc.collection)
    else:
        scenario_id = reference = collection = None
        expected = []

    if mode == "Grabado" and sc is not None:
        pair = run_recorded_both(sc.key)
        if pair is None:
            st.error("No hay grabación válida para este escenario (falta o es de un "
                      "esquema anterior) -- corre `uv run python agent/"
                      f"record_demo_traces.py --only {sc.key}` para regenerarla.")
            return
    else:
        ollama_ok, ollama_msg = check_ollama_ready()
        if not ollama_ok:
            st.error(f"No se puede correr en vivo -- {ollama_msg}")
            return
        pair = run_live_both(question, scenario_id, reference, expected, collection)

    st.session_state.history.append({
        "question": question,
        "scenario_key": sc.key if sc else None,
        "scenario_type": sc.scenario_type if sc else "Consulta libre",
        "mode": mode,
        "timestamp": dt.datetime.now().strftime("%H:%M:%S"),
        "rag": pair["rag"],
        "mas": pair["mas"],
    })
    st.session_state.active_view = ("chat", len(st.session_state.history) - 1)


# --------------------------------------------------------------------------- #
# Render: diagramas (RAG: un agente + recuperación; MAS: árbol de agentes)
# --------------------------------------------------------------------------- #

def render_rag_diagram(record: dict) -> None:
    st.html(
        '<div class="rag-node"><div class="rag-agent-box">Agente RAG</div>'
        '<div class="rag-arrow">&darr;</div>'
        '<div class="rag-db">ChromaDB</div></div>'
    )


_BADGE = {"topology": "TOPOLOGY", "logs": "LOGS", "persistence": "PERSISTENCE",
          "navigator": "NAVIGATOR"}


def _tree_html(rep: dict) -> str:
    branches = []
    for f in rep.get("evidence", []):
        agent = f.get("agent", "?")
        if agent == "counterfactual":
            continue
        badge = _BADGE.get(agent, agent.upper())
        cites = f.get("edges_cited") or []
        leaves = "".join(
            f'<div class="tree-leaf">{html.escape(str(e.get("tool", "?")))}</div>'
            for e in cites
        ) or '<div class="tree-leaf-empty">sin tool-calls</div>'
        branches.append(
            f'<div class="tree-branch"><div class="tree-node">{badge}</div>'
            f'<div class="tree-leaves">{leaves}</div></div>'
        )
    cf = [f for f in rep.get("evidence", []) if f.get("agent") == "counterfactual"]
    cf_html = ""
    if cf:
        verdict = (cf[-1].get("edges_cited") or [{}])[0].get("verdict", "?")
        css = "cf-confirmed" if str(verdict).lower() == "confirmed" else "cf-rejected"
        cf_html = (f'<div style="text-align:center;margin-top:12px;">'
                   f'Verificación contrafactual: <span class="{css}">'
                   f'{html.escape(str(verdict).upper())}</span></div>')

    return (
        '<div class="tree-wrap"><div class="tree-root-wrap">'
        '<div class="tree-root">Orquestador</div></div>'
        f'<div class="tree-row">{"".join(branches)}</div></div>{cf_html}'
    )


def render_mas_diagram(record: dict) -> None:
    rep1 = record["reps"][0]
    st.html(_tree_html(rep1))

    n_reps = len(record["reps"])
    if n_reps > 1:
        with st.expander(f"Ver las otras {n_reps - 1} repeticiones"):
            for rep in record["reps"][1:]:
                st.markdown(f"**Repetición {rep['rep']}**")
                st.html(_tree_html(rep))
                st.divider()


# --------------------------------------------------------------------------- #
# Render: informe (respuesta completa, ya renderizada como markdown)
# --------------------------------------------------------------------------- #

def render_rag_details(record: dict) -> None:
    rep1 = record["reps"][0]
    chunks = rep1.get("retrieved_chunks", [])
    with st.expander(f"Chunks recuperados, repetición 1 ({len(chunks)})"):
        for c in chunks:
            st.markdown(f"**{c['id']}**  ·  distancia={c['distance']}  ·  "
                        f"`{c.get('metadata', {}).get('artifact_type', '?')}`")
            st.caption((c.get("text") or "")[:220])

    st.markdown("**Respuesta** (repetición 1)")
    with st.container(border=True):
        st.markdown(rep1["answer"])


def render_mas_details(record: dict) -> None:
    rep1 = record["reps"][0]
    st.markdown("**Respuesta sintetizada** (repetición 1)")
    with st.container(border=True):
        st.markdown(rep1["answer"])


# --------------------------------------------------------------------------- #
# Render: panel de métricas comparativas (tabla angosta + gráficas verticales)
# --------------------------------------------------------------------------- #

def _metric_specs(rag_agg: dict, mas_agg: dict, rag_x: dict, mas_x: dict,
                   n_reps: int, partial: bool) -> list[tuple]:
    def fmt_pct(v): return f"{v:.1%}"
    def fmt_2f(v): return f"{v:.2f}"
    def fmt_0f(v): return f"{v:.0f}"
    def fmt_usd(v): return f"${v:.4f}"
    def fmt_yn(v): return "Sí" if v else "No"
    def fmt_rca(v): return f"{v:.0f}/{n_reps}"

    specs: list[tuple] = []
    if partial:
        specs += [
            ("Score juez (0-1)", None, None, True, fmt_2f),
            ("Acierto de causa raíz (RCA)", None, None, True, fmt_rca),
            (f"Majority@{n_reps}", None, None, True, fmt_yn),
            (f"Pass@{n_reps}", None, None, True, fmt_yn),
        ]
    else:
        specs += [
            ("Score juez (0-1)", rag_agg["score_mean"], mas_agg["score_mean"], True, fmt_2f),
            ("Acierto de causa raíz (RCA)", float(rag_x["rca_hits"]), float(mas_x["rca_hits"]),
             True, fmt_rca),
            (f"Majority@{n_reps}", float(rag_x["majority"]), float(mas_x["majority"]),
             True, fmt_yn),
            (f"Pass@{n_reps}", float(rag_x["passed"]), float(mas_x["passed"]), True, fmt_yn),
        ]
    specs += [
        ("Blast-F1", rag_agg["blast_f1_mean"], mas_agg["blast_f1_mean"], True, fmt_2f),
        ("Sin grounding / alucinación", rag_agg["ungrounded_rate_mean"],
         mas_agg["ungrounded_rate_mean"], False, fmt_pct),
        ("Latencia media (ms)", rag_agg["latency_ms_mean"], mas_agg["latency_ms_mean"],
         False, fmt_0f),
        ("Tokens entrada (media)", rag_x["input_tokens_mean"], mas_x["input_tokens_mean"],
         False, fmt_0f),
        ("Tokens salida (media)", rag_agg["output_tokens_mean"], mas_agg["output_tokens_mean"],
         False, fmt_0f),
        ("Costo estimado (USD/consulta, Sonnet 4.6)", rag_x["cost_usd_mean"],
         mas_x["cost_usd_mean"], False, fmt_usd),
    ]
    return specs


def render_metrics_panel(rag_record: dict, mas_record: dict) -> None:
    rag_agg, mas_agg = rag_record["aggregate"], mas_record["aggregate"]
    partial = rag_record.get("partial") or mas_record.get("partial")
    rag_x, mas_x = extra_metrics(rag_record), extra_metrics(mas_record)
    n_reps = rag_x["n_reps"]

    st.markdown(f"#### Métricas ({n_reps} repeticiones reales de esta consulta)")
    if partial:
        st.caption(
            "Consulta libre sin ground truth curado: Score/RCA/Majority/Pass no "
            "aplican (\"N/D\"). Los escenarios A-D sí tienen ground truth curado.")

    specs = _metric_specs(rag_agg, mas_agg, rag_x, mas_x, n_reps, partial)
    labels = [s[0] for s in specs]
    rag_disp = [s[4](s[1]) if s[1] is not None else "N/D" for s in specs]
    mas_disp = [s[4](s[2]) if s[2] is not None else "N/D" for s in specs]
    display_df = pd.DataFrame({"RAG": rag_disp, "MAS-KG": mas_disp}, index=labels)

    def _style(_df: pd.DataFrame) -> pd.DataFrame:
        styles = pd.DataFrame("color:#241C1C;", index=display_df.index, columns=display_df.columns)
        for label, rag_v, mas_v, higher, _fmt in specs:
            if rag_v is None or mas_v is None or rag_v == mas_v:
                continue
            rag_wins = (rag_v > mas_v) if higher else (rag_v < mas_v)
            winner = "RAG" if rag_wins else "MAS-KG"
            styles.loc[label, winner] = "color:#B0202E; font-weight:700;"
        return styles

    styled = display_df.style.apply(_style, axis=None)
    narrow = st.columns([1, 3, 1])
    with narrow[1]:
        st.table(styled)
    st.caption("En rojo, el sistema con mejor valor por métrica.")

    st.markdown("**Comparación gráfica** (barras verticales)")
    g1, g2 = st.columns(2)
    with g1:
        st.caption("Score / Blast-F1 / sin grounding (escala 0-1)")
        score_spec = [("blast_f1_mean", "Blast-F1"), ("ungrounded_rate_mean", "Sin grounding")]
        if not partial:
            score_spec = [("score_mean", "Score juez")] + score_spec
        st.bar_chart(comparison_bar_df(rag_agg, mas_agg, score_spec), stack=False)
    with g2:
        st.caption("Latencia media (ms)")
        st.bar_chart(comparison_bar_df(rag_agg, mas_agg, [("latency_ms_mean", "Latencia")]),
                     stack=False)

    g3, g4 = st.columns(2)
    with g3:
        st.caption("Tokens (media, entrada + salida)")
        tok_df = pd.DataFrame({
            "Entrada": {"RAG": rag_x["input_tokens_mean"], "MAS-KG": mas_x["input_tokens_mean"]},
            "Salida": {"RAG": rag_agg["output_tokens_mean"], "MAS-KG": mas_agg["output_tokens_mean"]},
        })
        st.bar_chart(tok_df)
    with g4:
        st.caption("Costo estimado (USD/consulta)")
        cost_df = pd.DataFrame({
            "Costo": {"RAG": rag_x["cost_usd_mean"], "MAS-KG": mas_x["cost_usd_mean"]},
        })
        st.bar_chart(cost_df)


# --------------------------------------------------------------------------- #
# Render: un informe completo -- orden: métricas -> diagrama -> informe
# --------------------------------------------------------------------------- #

def render_report(entry: dict) -> None:
    st.caption(f"{entry['timestamp']} · {entry['scenario_type']} · Modo: {entry['mode']}")

    render_metrics_panel(entry["rag"], entry["mas"])

    st.divider()
    st.markdown("#### Trace de agentes")
    col_rag, col_mas = st.columns(2)
    with col_rag:
        st.markdown("**RAG (baseline)**")
        render_rag_diagram(entry["rag"])
    with col_mas:
        st.markdown("**MAS-KG (propuesta)**")
        render_mas_diagram(entry["mas"])

    st.divider()
    st.markdown("#### Informe de resultados")
    col_rag2, col_mas2 = st.columns(2)
    with col_rag2:
        render_rag_details(entry["rag"])
    with col_mas2:
        render_mas_details(entry["mas"])

    if entry["scenario_key"]:
        cmp = load_comparison()
        if cmp is not None:
            sc = SCENARIOS[entry["scenario_key"]]
            st.divider()
            st.markdown("**Contexto agregado** (benchmark completo, referencia, no de esta consulta)")
            for line in agg_context_lines(sc, cmp):
                st.markdown(f"- {line}")


# --------------------------------------------------------------------------- #
# Render: página de resultados del benchmark completo (n=56)
# --------------------------------------------------------------------------- #

_BENCHMARK_FIGURES = [
    ("fig6_v2_cliffs_delta.png", "Cliff's delta por métrica (RAG vs MAS-KG, n=56)"),
    ("fig7_v2_fp_controls.png", "Falsos positivos en controles sin fallo (S0a-S0d)"),
    ("fig8_v2_perturbation.png", "Delta base -> perturbado por sistema (n=19 c/u)"),
    ("fig9_v2_majority_pass.png", "Majority@3 vs Pass@3 (EoG)"),
]


def render_benchmark_page() -> None:
    st.markdown("## Resultados del benchmark completo (n=56)")
    st.caption(
        "Figuras generadas de antemano a partir de experiments/comparison_v2.json -- "
        "post-procesado puro, no se recalculan aquí "
        "(ver experiments/benchmark_v2_figures.py).")
    fig_dir = REPO_ROOT / "experiments" / "figures"
    cols = st.columns(2)
    for i, (fname, caption) in enumerate(_BENCHMARK_FIGURES):
        path = fig_dir / fname
        with cols[i % 2]:
            if path.exists():
                st.image(str(path), caption=caption, use_container_width=True)
            else:
                st.warning(f"No se encontró {fname} en {fig_dir}")


# --------------------------------------------------------------------------- #
# Sidebar: sistema bajo prueba + historial de consultas (tipo ChatGPT)
# --------------------------------------------------------------------------- #

def render_sidebar() -> None:
    with st.sidebar:
        st.markdown("### Sistema bajo prueba")
        st.selectbox(
            "Repositorio evaluado",
            ["Online Boutique (activo)", "Otro monorepo -- próximamente",
             "Arquitectura poly-repo -- próximamente"],
            index=0, disabled=True,
        )

        st.divider()
        st.markdown("### Historial")
        if st.session_state.history:
            if st.button("Limpiar historial", use_container_width=True):
                st.session_state.history = []
                st.session_state.active_view = None
                st.rerun()
            for idx in range(len(st.session_state.history) - 1, -1, -1):
                entry = st.session_state.history[idx]
                label = entry["question"].strip()
                if len(label) > 44:
                    label = label[:42].rstrip() + "…"
                active = st.session_state.active_view == ("chat", idx)
                if st.button(("> " if active else "") + label, key=f"hist_{idx}",
                             use_container_width=True):
                    st.session_state.active_view = ("chat", idx)
                    st.rerun()
        else:
            st.caption("Sin consultas todavía.")

        st.divider()
        if st.button("Ver resultados del benchmark (n=56)", use_container_width=True):
            st.session_state.active_view = "benchmark"
            st.rerun()


# --------------------------------------------------------------------------- #
# main
# --------------------------------------------------------------------------- #

def main() -> None:
    render_sidebar()

    st.html(
        '<div class="demo-banner"><b>Online Boutique</b> -- microservicios bajo prueba'
        '<br><span>Grafo de conocimiento (Memgraph) vs. RAG vectorial (ChromaDB) -- '
        'ambos sobre Claude Sonnet 4.6</span></div>'
    )

    with st.container(border=True):
        st.html('<div class="composer-title">Nueva consulta</div>')
        free_q = st.text_input("Pregunta libre", placeholder="Escribe una pregunta sobre el sistema…",
                                label_visibility="collapsed")
        ask_col, mode_col = st.columns([1, 2])
        ask_clicked = ask_col.button("Preguntar", disabled=not free_q.strip())
        mode_col.caption("Consulta libre: siempre en vivo (sin ground truth para grabar).")

        st.markdown("**o elegir un escenario**")
        chip_cols = st.columns(4)
        chip_clicked: str | None = None
        for i, key in enumerate(ORDER):
            sc = SCENARIOS[key]
            with chip_cols[i]:
                with st.container(border=True):
                    st.html(f'<span class="badge badge-type">{html.escape(sc.scenario_type)}</span>')
                    st.markdown(f"**{sc.label}**")
                    st.caption(sc.question)
                    if st.button("Usar este escenario", key=f"chip_{key}", use_container_width=True):
                        chip_clicked = key

        scenario_mode = st.radio("Modo para escenarios", ["Grabado", "Vivo"], horizontal=True,
                                  key="scenario_mode",
                                  help="Grabado = instantáneo (pre-calculado). "
                                       "Vivo = 3 repeticiones reales, ~3-5 min.")

    if ask_clicked and free_q.strip():
        execute(None, free_q.strip(), "Vivo")
    if chip_clicked:
        sc = SCENARIOS[chip_clicked]
        mode = scenario_mode if sc.live_allowed else "Grabado"
        if mode == "Vivo" and not sc.live_allowed:
            st.warning(f"{sc.label} es siempre modo Grabado -- ver la nota del escenario.")
        execute(sc, sc.question, mode)

    view = st.session_state.active_view
    if view == "benchmark":
        render_benchmark_page()
    elif isinstance(view, tuple) and view[0] == "chat" and 0 <= view[1] < len(st.session_state.history):
        entry = st.session_state.history[view[1]]
        st.html(
            '<div class="query-ref"><span class="query-ref-label">Consulta actual</span><br>'
            f'<span class="query-ref-text">{html.escape(entry["question"])}</span></div>'
        )
        render_report(entry)
    else:
        st.info("Todavía no se ejecutó ninguna consulta. Escribe una pregunta o elige un "
                "escenario arriba.")


if __name__ == "__main__":
    main()
