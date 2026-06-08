"""Genera el CSV de importación de Jira a partir de la replanificación del TFG.

Jerarquía: Epic (Objetivo) -> Story (Semana) -> Sub-task (bloque diario).
Vinculación en el importador clásico de Jira (External System Import -> CSV):
  * Epics: llevan "Epic Name".
  * Stories: se cuelgan del epic vía "Epic Link" = Epic Name del epic.
  * Sub-tasks: se cuelgan de su story vía "Parent Id" = "Issue Id" de la story.

Uso:
    python docs/jira/build_jira_csv.py
Salida:
    docs/jira/replanificacion_jira.csv
"""

from __future__ import annotations

import csv
from pathlib import Path

OUT = Path(__file__).parent / "replanificacion_jira.csv"

COLUMNS = [
    "Issue Id", "Issue Type", "Summary", "Epic Name", "Epic Link",
    "Parent Id", "Start Date", "Due Date", "Labels", "Description",
]

# --------------------------------------------------------------------------- #
# Epics = Objetivos del perfil + Documento + Paper + Gestión
# --------------------------------------------------------------------------- #
EPICS = [
    # id, epic_name, summary, labels, description
    (100, "O1 KG base",
     "O1 — Grafo de Conocimiento base (topología)", "tfg;O1",
     "Topología y dependencias del cluster en Memgraph. Estado: COMPLETO (proto/manifest/db extractors, KG poblado y benchmarkeado). Solo resta documentar."),
    (101, "O2 Baseline RAG",
     "O2 — Diagnóstico del baseline RAG", "tfg;O2",
     "Caracterizar empíricamente las vulnerabilidades del RAG vectorial centralizado (ceguera a dependencias / alucinación estructural). Grupo de control del experimento."),
    (102, "O3 MAS-KG",
     "O3 — Diseño del Sistema Multi-Agente (MAS-KG)", "tfg;O3",
     "Arquitectura multi-agente con contexto topológico sobre el KG: navegación determinista, MoE (topología/logs/métricas), memoria por agente, validación contrafactual e híbrido nube-local. Cuello de botella crítico."),
    (103, "O4 Evaluacion",
     "O4 — Evaluación comparativa MAS vs RAG", "tfg;O4",
     "Comparación bajo fairness: precisión diagnóstica, latencia, tokens, falsos positivos, tasa de alucinación estructural. Estadística (Wilcoxon/bootstrap, IC, tamaño de efecto) y ablations."),
    (104, "Documento TFG",
     "Documento TFG (34 pp.)", "tfg;doc",
     "Documento de grado: marco referencial, metodología, resultados, discusión y conclusiones. Pista paralela de redacción desde S1."),
    (105, "Paper y difusion",
     "Paper y difusión (arXiv + workshop)", "tfg;paper",
     "Draft IMRaD (4-8 pp.), abstract arXiv, paquete de reproducibilidad y envío a workshop SE+IA (NIER/AIware/LLM4Code)."),
    (106, "Gestion y revisiones",
     "Gestión, revisiones con tutora y buffer", "tfg;gestion",
     "Hitos de revisión con Ph.D. Da Silva Ovando y buffer de contingencia (20-26 jul). Sin trabajo de implementación nuevo en buffer."),
]

# --------------------------------------------------------------------------- #
# Stories = semanas (y entregables transversales)
# story_id, epic_name, summary, start, due, labels, description
# --------------------------------------------------------------------------- #
STORIES = [
    (210, "O1 KG base", "O1 — Documentar topología del KG (Fase 1)",
     "2026-06-01", "2026-06-07", "tfg;O1",
     "Documentar extractores de Fase 1 y la topología poblada en Memgraph (67 nodos / 79 rels / 20 CALLS) para Metodología y Resultados."),

    (201, "O2 Baseline RAG", "S1 — Cerrar el baseline RAG (1–7 jun)",
     "2026-06-01", "2026-06-07", "tfg;O2;semana-S1",
     "Congelar resultados del grupo de control. Exit: baseline reproducible (3 corridas estables) + tabla de métricas + >=1 figura de alucinación estructural + snapshot de corpus y KG con seed."),

    (202, "O3 MAS-KG", "S2 — Núcleo MAS: navegación sobre KG (8–14 jun)",
     "2026-06-08", "2026-06-14", "tfg;O3;semana-S2",
     "Agente que razona sobre el KG con herramientas deterministas. Exit: MAS-single resuelve >=1 escenario donde el baseline alucina, con traza de grafo verificable."),

    (203, "O3 MAS-KG", "S3 — MAS multi-agente MoE + memoria (15–21 jun)",
     "2026-06-15", "2026-06-21", "tfg;O3;semana-S3;pico",
     "Arquitectura especializada (Topología/Logs/Métricas) + memoria por agente. SEMANA PICO 9-10 h/día. Exit: MAS orquestado produce RCA para las 12 consultas E2E sin intervención manual."),

    (204, "O3 MAS-KG", "S4 — Contrafactual + híbrido + hardening (22–28 jun)",
     "2026-06-22", "2026-06-28", "tfg;O3;semana-S4;pico",
     "Validación contrafactual, híbrido nube-local, hardening y congelamiento. SEMANA PICO. Exit: MAS v1.0 etiquetado en git, determinista bajo seed, listo para evaluación ciega. Recorte #1: si no congela, soltar híbrido nube-local."),

    (205, "O4 Evaluacion", "S5 — Evaluación comparativa (29 jun–5 jul)",
     "2026-06-29", "2026-07-05", "tfg;O4;semana-S5;pico",
     "MAS-KG vs RAG bajo fairness con rigor estadístico. SEMANA PICO. Exit: tabla maestra + tests de significancia + >=4 figuras publicables + datos crudos versionados."),

    (206, "Documento TFG", "S6 — Documento TFG, cap. 3-7 (6–12 jul)",
     "2026-07-06", "2026-07-12", "tfg;doc;semana-S6",
     "Borrador completo del documento (estructura del perfil, 34 pp.). Exit: documento v1 completo enviado a tutora."),

    (207, "Documento TFG", "S7a — Pulido documento + defensa (13–19 jul)",
     "2026-07-13", "2026-07-19", "tfg;doc;semana-S7",
     "Incorporar feedback de tutora, pulir figuras y preparar defensa. Exit: versión final del documento."),

    (208, "Paper y difusion", "S7b — Draft paper + reproducibilidad (13–19 jul)",
     "2026-07-13", "2026-07-19", "tfg;paper;semana-S7",
     "Draft de paper IMRaD, abstract arXiv y paquete de reproducibilidad. Exit: preprint draft listo."),

    (209, "Gestion y revisiones", "Buffer — Revisiones finales (20–26 jul)",
     "2026-07-20", "2026-07-26", "tfg;gestion;buffer",
     "Revisiones finales de tutora, formato UPB, ensayo de defensa, envío del preprint. Sin trabajo de implementación nuevo."),

    (211, "Gestion y revisiones", "Hitos de revisión con tutora",
     "2026-06-07", "2026-07-19", "tfg;gestion;hitos",
     "Cinco hitos de revisión con Ph.D. Da Silva Ovando a lo largo del cronograma."),
]

# --------------------------------------------------------------------------- #
# Sub-tasks = bloques diarios. (parent_story_id, summary, start, due, description)
# --------------------------------------------------------------------------- #
SUBTASKS = [
    # ---- S1 (201) ----
    (201, "S1.D1-2 — Eval runner de las 12 consultas (3 reps, T=0)",
     "2026-06-01", "2026-06-02",
     "7 benchmark KG + 5 escenarios de fallo; captura de tokens y latencia. [HECHO]"),
    (201, "S1.D2-3 — judge_rca() vs ground truth (juez independiente DeepSeek)",
     "2026-06-02", "2026-06-03",
     "Rúbrica: servicio raíz correcto, blast radius, mecanismo. Juez en modelo distinto al evaluado para evitar sesgo de auto-preferencia. [HECHO]"),
    (201, "S1.D3-4 — detect_hallucination() verificado contra Memgraph",
     "2026-06-03", "2026-06-04",
     "Extrae relaciones afirmadas y verifica cada arista contra el KG; marca inexistentes como alucinación estructural. [HECHO]"),
    (201, "S1.D5 — Reporte JSON + Markdown; congelar resultados",
     "2026-06-05", "2026-06-05",
     "Generar experiments/rag_baseline_results.json y rag_baseline_report.md; congelar el baseline."),
    (201, "S1.D6-7 — Análisis (Etapa 2.4) + sección resultados-baseline",
     "2026-06-06", "2026-06-07",
     "Foco en S3/S4 y Q2/Q5/Q6/Q7. Documentar entity-blindness (S4) formalmente."),

    # ---- S2 (202) ----
    (202, "S2.D1-2 — Capa de herramientas Cypher sobre Memgraph",
     "2026-06-08", "2026-06-09",
     "find_callers, find_callees, trace_path, blast_radius, owns_db, schema_of — cada una consulta determinista."),
    (202, "S2.D3-4 — Agente KG-navigator (LangGraph)",
     "2026-06-10", "2026-06-11",
     "Decide qué herramientas invocar para diagnosticar. Mismo LLM/fairness que el baseline."),
    (202, "S2.D5-6 — Loop multi-salto + RCA con citación de aristas",
     "2026-06-12", "2026-06-13",
     "Razonamiento multi-salto y ensamblado de RCA con trazabilidad de aristas del grafo."),
    (202, "S2.D7 — E2E sobre 1 escenario (S4 PaymentService)",
     "2026-06-14", "2026-06-14",
     "Demostrar que el MAS llega donde el baseline falla."),

    # ---- S3 (203) ----
    (203, "S3.D1-3 — Agentes especializados + orquestador (MoE)",
     "2026-06-15", "2026-06-17",
     "Topología (navega KG), Logs (fault logs sintéticos), Métricas/Estado. Orquestador que enruta y agrega."),
    (203, "S3.D4-5 — Memoria por agente (code digital twin ligero)",
     "2026-06-18", "2026-06-19",
     "Persistencia de hallazgos entre pasos; notas de diseño/decisiones."),
    (203, "S3.D6-7 — MAS sobre 5 escenarios + 7 benchmarks",
     "2026-06-20", "2026-06-21",
     "Correr el MAS completo sobre las 12 consultas."),

    # ---- S4 (204) ----
    (204, "S4.D1-2 — Validación contrafactual (inspirada en LIDL)",
     "2026-06-22", "2026-06-23",
     "El agente simula '¿y si este servicio cae?' sobre el grafo y autoverifica su hipótesis -> reduce falsos positivos."),
    (204, "S4.D3-4 — Procesamiento híbrido nube-local",
     "2026-06-24", "2026-06-25",
     "Decidir pasos Claude (razonamiento) vs local/Ollama (extracción/embeddings); medir ahorro de tokens."),
    (204, "S4.D5-6 — Hardening, logging reproducible, seed, snapshot",
     "2026-06-26", "2026-06-27",
     "Manejo de errores, seed fija, snapshot del MAS."),
    (204, "S4.D7 — Congelamiento de código del MAS v1.0",
     "2026-06-28", "2026-06-28",
     "A partir de aquí solo se evalúa; no se cambia lógica (no afinar al test)."),

    # ---- S5 (205) ----
    (205, "S5.D1-2 — Correr ambos sistemas (12×3) y capturar métricas",
     "2026-06-29", "2026-06-30",
     "Precisión diagnóstica, latencia, tokens, falsos positivos, alucinación estructural."),
    (205, "S5.D3 — Estadística (Wilcoxon/bootstrap, IC, tamaño de efecto)",
     "2026-07-01", "2026-07-01",
     "Significancia de las diferencias entre sistemas."),
    (205, "S5.D4 — Ablations",
     "2026-07-02", "2026-07-02",
     "MAS sin contrafactual; MAS sin MoE (agente único); baseline con top-k variado. Aísla aportes."),
    (205, "S5.D5 — Figuras finales",
     "2026-07-03", "2026-07-03",
     "Barras comparativas, matriz de aciertos por escenario, distribución de tokens."),
    (205, "S5.D6-7 — Capítulo de resultados + discusión",
     "2026-07-04", "2026-07-05",
     "Interpretación honesta, incluidos casos donde el MAS no gane."),

    # ---- S6 (206) ----
    (206, "S6.D1 — Cap. 3 Marco referencial",
     "2026-07-06", "2026-07-06",
     "Ampliar conceptual/teórico: RIG, SPADE, LogicLens, TrioXpert, CDT, MoE."),
    (206, "S6.D2 — Cap. 4 Metodología",
     "2026-07-07", "2026-07-07",
     "Enfoque cuantitativo, diseño experimental, fairness, métricas."),
    (206, "S6.D3-4 — Cap. 5 Resultados + análisis",
     "2026-07-08", "2026-07-09",
     "Volcar S5."),
    (206, "S6.D5 — Discusión + Conclusiones y trabajo futuro",
     "2026-07-10", "2026-07-10",
     "Aquí entra el sync incremental como trabajo futuro si no se implementó."),
    (206, "S6.D6 — Resumen ejecutivo, abstract, ajuste intro/estado del arte",
     "2026-07-11", "2026-07-11",
     "Alinear lo ya redactado en el perfil a los hallazgos."),
    (206, "S6.D7 — Revisión de coherencia + referencias (BibTeX)",
     "2026-07-12", "2026-07-12",
     "Revisión integral."),

    # ---- S7a doc (207) ----
    (207, "S7.D1-2 — Incorporar feedback de tutora + pulir figuras",
     "2026-07-13", "2026-07-14",
     "Pulir redacción y figuras según revisión."),
    (207, "S7.D6 — Preparación de defensa (slides + demo en vivo S4)",
     "2026-07-18", "2026-07-18",
     "Demo del MAS sobre el escenario S4."),
    (207, "S7.D7 — Versión final del documento",
     "2026-07-19", "2026-07-19",
     "Definition of Done: documento TFG completo y revisado."),

    # ---- S7b paper (208) ----
    (208, "S7.D3-4 — Draft de paper IMRaD + abstract arXiv",
     "2026-07-15", "2026-07-16",
     "4-8 pp. formato workshop reutilizando resultados."),
    (208, "S7.D5 — Paquete de reproducibilidad",
     "2026-07-17", "2026-07-17",
     "README, requirements/uv.lock, seeds, scripts de un comando, snapshot de datos, instrucciones Memgraph."),

    # ---- Buffer (209) ----
    (209, "Buffer — Correcciones de formato UPB + ensayo de defensa + envío preprint",
     "2026-07-20", "2026-07-26",
     "Contingencia y revisiones finales."),

    # ---- Hitos (211) ----
    (211, "Hito ~7 jun — Resultados baseline + replanificación",
     "2026-06-07", "2026-06-07",
     "Mostrar caracterización de alucinación + esta replanificación."),
    (211, "Hito ~21 jun — MAS funcional",
     "2026-06-21", "2026-06-21",
     "Demo del MAS resolviendo escenarios."),
    (211, "Hito ~5 jul — Evaluación completa",
     "2026-07-05", "2026-07-05",
     "Tablas/figuras de resultados comparativos."),
    (211, "Hito ~12 jul — Borrador documento v1",
     "2026-07-12", "2026-07-12",
     "Documento completo para revisión de fondo."),
    (211, "Hito ~19 jul — Versión final",
     "2026-07-19", "2026-07-19",
     "Documento + defensa."),
]


def story_label(story_id: int) -> str:
    for sid, _epic, _sum, _s, _d, labels, _desc in STORIES:
        if sid == story_id:
            return labels
    return "tfg"


def main() -> None:
    rows = []

    for eid, epic_name, summary, labels, desc in EPICS:
        rows.append({
            "Issue Id": eid, "Issue Type": "Epic", "Summary": summary,
            "Epic Name": epic_name, "Epic Link": "", "Parent Id": "",
            "Start Date": "", "Due Date": "", "Labels": labels, "Description": desc,
        })

    for sid, epic_name, summary, start, due, labels, desc in STORIES:
        rows.append({
            "Issue Id": sid, "Issue Type": "Story", "Summary": summary,
            "Epic Name": "", "Epic Link": epic_name, "Parent Id": "",
            "Start Date": start, "Due Date": due, "Labels": labels, "Description": desc,
        })

    next_id = 300
    for parent_id, summary, start, due, desc in SUBTASKS:
        rows.append({
            "Issue Id": next_id, "Issue Type": "Sub-task", "Summary": summary,
            "Epic Name": "", "Epic Link": "", "Parent Id": parent_id,
            "Start Date": start, "Due Date": due,
            "Labels": story_label(parent_id), "Description": desc,
        })
        next_id += 1

    with OUT.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)

    n_epic = sum(1 for r in rows if r["Issue Type"] == "Epic")
    n_story = sum(1 for r in rows if r["Issue Type"] == "Story")
    n_sub = sum(1 for r in rows if r["Issue Type"] == "Sub-task")
    print(f"[OK] {OUT}")
    print(f"     {n_epic} epics + {n_story} stories + {n_sub} sub-tasks = {len(rows)} filas")


if __name__ == "__main__":
    main()
