"""
EVAL-020/021 — Figuras comparativas MAS-KG vs RAG baseline (+ ablations)
=======================================================================
Genera el set de figuras publicables del Objetivo 4 **directamente desde los JSON
congelados** (`experiments/*results*.json`). Puro post-procesado — sin llamadas a
API/KG (RNF2), así que nunca perturba a los sistemas congelados y es regenerable.

Uso:
    uv run python experiments/mas_vs_baseline_figures.py

Salidas (PNG en experiments/figures/):
    fig1_headline_quality.png        — 4 métricas de calidad, baseline vs MAS full
    fig2_cost_latency_tokens.png     — el costo: latencia y tokens (el Δ significativo)
    fig3_hallucination_per_question.png — alucinación estructural por pregunta
    fig4_rootcause_matrix.png        — matriz de acierto de causa raíz por escenario (EVAL-021)
    fig5_ablations.png               — contribución aislada de MoE / contrafactual / memoria
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).parent.parent
EXP = ROOT / "experiments"
OUT = EXP / "figures"
OUT.mkdir(parents=True, exist_ok=True)

# Fuentes congeladas (mismo esquema JSON para todas).
FILES = {
    "baseline":          EXP / "rag_baseline_results.json",
    "mas-full":          EXP / "mas_results.json",
    "single-agent":      EXP / "mas_results_single-agent.json",
    "no-counterfactual": EXP / "mas_results_no-counterfactual.json",
    "no-memory":         EXP / "mas_results_no-memory.json",
}

# Paleta.
C_BASE = "#bab0ac"   # gris cálido (sistema de referencia)
C_MAS  = "#4c78a8"   # azul (sistema propuesto)
HALLUC = "#e45756"   # rojo (alucinación / costo)
OK     = "#54a24b"   # verde (acierto)
GREY   = "#9c9c9c"
ABL_COLORS = {
    "mas-full":          "#4c78a8",
    "single-agent":      "#f58518",
    "no-counterfactual": "#e45756",
    "no-memory":         "#72b7b2",
}

# blast-F1 sólo está definido para preguntas de impacto (espejo de rag_eval_runner).
BLAST_CATS = {"blast_radius", "failure_domain"}


def is_blast_applicable(kind, category) -> bool:
    return kind == "scenario" or category in BLAST_CATS


def load(tag: str) -> dict:
    d = json.loads(FILES[tag].read_text(encoding="utf-8"))
    return {
        "summary": d.get("summary", {}),
        "meta": d.get("meta", {}),
        "by_id": {r["id"]: r for r in d["results"]},
        "ids": [r["id"] for r in d["results"]],
    }


def tokens_mean(data: dict) -> float:
    """Media por pregunta de (input+output) promediado sobre reps."""
    per_q = []
    for r in data["by_id"].values():
        per_q.append(float(np.mean(
            [rep["input_tokens"] + rep["output_tokens"] for rep in r["reps"]])))
    return float(np.mean(per_q)) if per_q else 0.0


def rc_hits_binary(data: dict) -> int:
    """Preguntas con acierto de causa raíz por mayoría de reps (umbral 0.5)."""
    return sum(1 for r in data["by_id"].values()
               if r["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5)


# --------------------------------------------------------------------------- #
# Fig 1 — Headline: 4 métricas de calidad, baseline vs MAS full
# --------------------------------------------------------------------------- #

def fig1_headline(base: dict, mas: dict) -> Path:
    labels = ["Alucinación\nmacro ↓", "Score juez ↑", "Blast-F1 ↑",
              "Acierto causa\nraíz (n/12) ↑"]
    n = base["summary"]["n_questions"]
    base_vals = [
        base["summary"]["halluc_rate_mean"],
        base["summary"]["score_mean"],
        base["summary"]["blast_f1_mean"],
        rc_hits_binary(base) / n,
    ]
    mas_vals = [
        mas["summary"]["halluc_rate_mean"],
        mas["summary"]["score_mean"],
        mas["summary"]["blast_f1_mean"],
        rc_hits_binary(mas) / n,
    ]
    x = np.arange(len(labels))
    w = 0.38
    fig, ax = plt.subplots(figsize=(9.5, 5.0))
    b1 = ax.bar(x - w / 2, base_vals, w, label="RAG baseline", color=C_BASE)
    b2 = ax.bar(x + w / 2, mas_vals, w, label="MAS-KG (full)", color=C_MAS)
    for bars in (b1, b2):
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.015,
                    f"{bar.get_height():.2f}", ha="center", fontsize=9)
    ax.set_xticks(x)
    ax.set_xticklabels(labels)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("0–1")
    ax.set_title("MAS-KG vs RAG baseline — métricas de calidad "
                 f"(12 preguntas × 3 reps, T=0)\n"
                 "↓ alucinación menor es mejor · ↑ resto mayor es mejor")
    ax.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    p = OUT / "fig1_headline_quality.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 2 — El costo: latencia y tokens (el único Δ significativo)
# --------------------------------------------------------------------------- #

def fig2_cost(base: dict, mas: dict) -> Path:
    fig, (axl, axt) = plt.subplots(1, 2, figsize=(10.5, 4.6))

    # Latencia (s)
    lat = [base["summary"]["latency_ms_mean"] / 1000,
           mas["summary"]["latency_ms_mean"] / 1000]
    bl = axl.bar(["RAG baseline", "MAS-KG"], lat, color=[C_BASE, HALLUC], width=0.55)
    for bar in bl:
        axl.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 0.6,
                 f"{bar.get_height():.1f}s", ha="center", fontsize=10)
    axl.set_ylabel("Latencia media (s)")
    axl.set_title(f"Latencia  ·  {lat[1] / lat[0]:.1f}× más lento\n"
                  "(Wilcoxon p=0.0005, Cliff's δ=0.88)")
    axl.set_ylim(0, max(lat) * 1.18)

    # Tokens
    tok = [tokens_mean(base), tokens_mean(mas)]
    bt = axt.bar(["RAG baseline", "MAS-KG"], tok, color=[C_BASE, HALLUC], width=0.55)
    for bar in bt:
        axt.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + max(tok) * 0.02,
                 f"{bar.get_height():,.0f}", ha="center", fontsize=10)
    axt.set_ylabel("Tokens totales medios / pregunta")
    axt.set_title(f"Tokens  ·  {tok[1] / tok[0]:.1f}× más caro")
    axt.set_ylim(0, max(tok) * 1.18)

    fig.suptitle("El costo del razonamiento topológico (descriptivo)", y=1.02,
                 fontsize=12)
    fig.tight_layout()
    p = OUT / "fig2_cost_latency_tokens.png"
    fig.savefig(p, dpi=150, bbox_inches="tight")
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 3 — Alucinación estructural por pregunta, baseline vs MAS
# --------------------------------------------------------------------------- #

def fig3_halluc_per_q(base: dict, mas: dict) -> Path:
    ids = mas["ids"]
    bv = [base["by_id"][i]["aggregate"]["halluc_rate_mean"] for i in ids]
    mv = [mas["by_id"][i]["aggregate"]["halluc_rate_mean"] for i in ids]
    x = np.arange(len(ids))
    w = 0.38
    fig, ax = plt.subplots(figsize=(11, 4.6))
    ax.bar(x - w / 2, bv, w, label="RAG baseline", color=C_BASE)
    ax.bar(x + w / 2, mv, w, label="MAS-KG (full)", color=HALLUC)
    ax.set_xticks(x)
    ax.set_xticklabels(ids)
    ax.set_ylabel("Tasa de alucinación estructural")
    ax.set_ylim(0, max(bv + mv) * 1.2 + 0.01)
    ax.set_title("Alucinación estructural por pregunta — el MAS-KG la lleva a ~0\n"
                 f"(macro: baseline {base['summary']['halluc_rate_mean']:.3f} → "
                 f"MAS {mas['summary']['halluc_rate_mean']:.3f})")
    ax.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    p = OUT / "fig3_hallucination_per_question.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 4 — Matriz de acierto de causa raíz por escenario (EVAL-021)
# --------------------------------------------------------------------------- #

def fig4_rootcause_matrix(systems: dict) -> Path:
    order = ["baseline", "mas-full", "single-agent", "no-counterfactual", "no-memory"]
    row_labels = ["RAG baseline", "MAS-KG full", "abl: single-agent",
                  "abl: no-counterfactual", "abl: no-memory"]
    ids = systems["mas-full"]["ids"]
    M = np.array([[systems[s]["by_id"][i]["aggregate"].get("root_cause_hit_rate", 0.0)
                   for i in ids] for s in order])

    fig, ax = plt.subplots(figsize=(11, 4.4))
    im = ax.imshow(M, cmap="RdYlGn", vmin=0, vmax=1, aspect="auto")
    ax.set_xticks(np.arange(len(ids)))
    ax.set_xticklabels(ids)
    ax.set_yticks(np.arange(len(order)))
    ax.set_yticklabels(row_labels)
    for r in range(M.shape[0]):
        for c in range(M.shape[1]):
            v = M[r, c]
            ax.text(c, r, f"{v:.2f}", ha="center", va="center",
                    color="black" if 0.25 < v < 0.85 else "white", fontsize=9)
    ax.set_title("Acierto de causa raíz por pregunta (fracción de reps, T=0)\n"
                 "verde = acierta · rojo = falla — Q1-Q7 benchmarks · S1-S5 escenarios")
    cbar = fig.colorbar(im, ax=ax, fraction=0.025, pad=0.02)
    cbar.set_label("hit rate (0–1)")
    fig.tight_layout()
    p = OUT / "fig4_rootcause_matrix.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 5 — Ablations: contribución aislada de cada capa
# --------------------------------------------------------------------------- #

def fig5_ablations(systems: dict) -> Path:
    order = ["mas-full", "single-agent", "no-counterfactual", "no-memory"]
    short = ["full", "−MoE\n(single)", "−contraf.", "−memoria"]
    colors = [ABL_COLORS[s] for s in order]

    halluc = [systems[s]["summary"]["halluc_rate_mean"] for s in order]
    score = [systems[s]["summary"]["score_mean"] for s in order]
    tokens = [tokens_mean(systems[s]) for s in order]
    latency = [systems[s]["summary"]["latency_ms_mean"] / 1000 for s in order]

    panels = [
        ("Alucinación macro ↓", halluc, "{:.3f}"),
        ("Score juez ↑", score, "{:.2f}"),
        ("Tokens / pregunta ↓", tokens, "{:,.0f}"),
        ("Latencia (s) ↓", latency, "{:.0f}"),
    ]
    fig, axes = plt.subplots(2, 2, figsize=(11, 7.2))
    for ax, (title, vals, fmt) in zip(axes.ravel(), panels):
        bars = ax.bar(short, vals, color=colors, width=0.62)
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() * 1.01 + 1e-3,
                    fmt.format(bar.get_height()), ha="center", va="bottom", fontsize=9)
        ax.set_title(title)
        ax.set_ylim(0, max(vals) * 1.20 + 1e-3)
        ax.margins(x=0.05)
    fig.suptitle("Ablations (cada barra = MAS full con una capa removida)\n"
                 "el contrafactual es el guardarraíl de alucinación · el MoE añade costo",
                 fontsize=12)
    fig.tight_layout(rect=(0, 0, 1, 0.95))
    p = OUT / "fig5_ablations.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


def main() -> None:
    systems = {tag: load(tag) for tag in FILES}
    base, mas = systems["baseline"], systems["mas-full"]

    paths = [
        fig1_headline(base, mas),
        fig2_cost(base, mas),
        fig3_halluc_per_q(base, mas),
        fig4_rootcause_matrix(systems),
        fig5_ablations(systems),
    ]
    for p in paths:
        print(f"[OK] {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
