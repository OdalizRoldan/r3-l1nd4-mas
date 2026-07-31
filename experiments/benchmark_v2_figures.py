"""
BEN-013 — Figuras del benchmark v2 (Objetivo 4, spec 004)
==========================================================
Genera las figuras del estudio de robustez v2 **directamente desde
`experiments/comparison_v2.json`** (BEN-012, ya congelado) y los JSON crudos.
Puro post-procesado, sin llamadas a API/KG (RNF2), regenerable.

Uso:
    uv run python experiments/benchmark_v2_figures.py

Salidas (PNG en experiments/figures/):
    fig6_v2_cliffs_delta.png   — forest plot de Cliff's delta por metrica (Sonnet,
                                  unico modelo disponible; BEN-008b bloqueada)
    fig7_v2_fp_controls.png    — tasa de falsos positivos en los 4 controles S0a-S0d
    fig8_v2_perturbation.png   — delta base->perturbado por sistema (score, causa raiz)
    fig9_v2_majority_pass.png  — Majority@3 vs Pass@3, RAG vs MAS-KG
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

COMPARISON_V2 = EXP / "comparison_v2.json"

# Misma paleta que mas_vs_baseline_figures.py (consistencia visual v1/v2).
C_BASE = "#bab0ac"
C_MAS = "#4c78a8"
HALLUC = "#e45756"
OK = "#54a24b"
GREY = "#9c9c9c"


def load_comparison() -> dict:
    return json.loads(COMPARISON_V2.read_text(encoding="utf-8"))


# --------------------------------------------------------------------------- #
# Fig 6 — Forest plot de Cliff's delta por metrica (RAG vs MAS, n=56, Sonnet)
# --------------------------------------------------------------------------- #

def fig6_cliffs_delta(cmp: dict) -> Path:
    metrics = cmp["rag_vs_mas"]["metrics"]
    order = ["score_mean", "blast_f1_mean", "ungrounded_rate_mean",
             "latency_ms_mean", "output_tokens_mean"]
    labels = {"score_mean": "Score juez", "blast_f1_mean": "Blast-F1",
              "ungrounded_rate_mean": "Sin grounding", "latency_ms_mean": "Latencia",
              "output_tokens_mean": "Tokens salida"}
    # True si un delta POSITIVO (MAS > RAG) es una buena noticia para el MAS.
    higher_is_better_for_mas = {
        "score_mean": True, "blast_f1_mean": True, "ungrounded_rate_mean": False,
        "latency_ms_mean": False, "output_tokens_mean": False,
    }
    ys = np.arange(len(order))
    deltas = [metrics[k]["cliffs_delta"] for k in order]
    # CI95% del delta de medias como proxy de incertidumbre (Cliff's delta en si
    # no tiene un CI cerrado con esta implementacion; se anota el Wilcoxon p).
    ps = [metrics[k]["wilcoxon_p"] for k in order]

    fig, ax = plt.subplots(figsize=(9, 5))
    colors = [OK if (d > 0) == higher_is_better_for_mas[k] else HALLUC
              for d, k in zip(deltas, order)]
    ax.scatter(deltas, ys, s=90, color=colors, zorder=3)
    ax.axvline(0, color=GREY, lw=1, ls="--", zorder=1)
    for y, d, p in zip(ys, deltas, ps):
        p_s = f"p={p:.4f}" if p is not None else "p=-"
        sig = "*" if (p is not None and p < 0.05) else ""
        ax.text(d + (0.03 if d >= 0 else -0.03), y, f"{d:+.2f}{sig}  ({p_s})",
                ha="left" if d >= 0 else "right", va="center", fontsize=9)
    ax.set_yticks(ys)
    ax.set_yticklabels([labels[k] for k in order])
    ax.set_xlim(-1.05, 1.05)
    ax.set_xlabel("Cliff's delta (MAS-KG vs RAG) — negativo favorece RAG, positivo favorece MAS\n"
                  "salvo Latencia/Tokens, donde negativo favorece MAS (menor costo)")
    ax.set_title("Benchmark v2 — Cliff's delta por metrica (n=56, Sonnet unico modelo)\n"
                 "* = Wilcoxon p<0.05 · modelos abiertos bloqueados (BEN-008b, endpoint caido)")
    ax.invert_yaxis()
    fig.tight_layout()
    p = OUT / "fig6_v2_cliffs_delta.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 7 — Tasa de falsos positivos en los controles S0a-S0d
# --------------------------------------------------------------------------- #

def fig7_fp_controls(cmp: dict) -> Path:
    fp = cmp["fp_rate_controls"]
    systems = ["RAG", "MAS-KG"]
    rates = [fp["rag"]["false_positive_rate"], fp["mas"]["false_positive_rate"]]
    ns = [fp["rag"]["n_reps"], fp["mas"]["n_reps"]]

    fig, ax = plt.subplots(figsize=(6.5, 5))
    bars = ax.bar(systems, [r * 100 for r in rates], color=[C_BASE, C_MAS], width=0.5)
    for bar, r, n in zip(bars, rates, ns):
        ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 2,
                f"{r:.0%}\n(n={n} reps)", ha="center", fontsize=10)
    ax.set_ylim(0, 115)
    ax.set_ylabel("Tasa de falsos positivos (%)")
    ax.set_title("Controles sin fallo S0a-S0d (prueba no-op, estilo AIOpsLab)\n"
                 "fraccion de repeticiones que NO reconocen un sistema sano")
    ax.axhline(100, color=GREY, lw=0.8, ls=":")
    fig.tight_layout()
    p = OUT / "fig7_v2_fp_controls.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 8 — Delta base->perturbado por sistema
# --------------------------------------------------------------------------- #

def fig8_perturbation(cmp: dict) -> Path:
    pert = cmp["perturbation_delta"]
    if not pert.get("rag") or not pert.get("mas"):
        return None
    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8))

    for ax, (label, data, color) in zip(
        axes,
        [("RAG", pert["rag"], C_BASE), ("MAS-KG", pert["mas"], C_MAS)],
    ):
        m = data["metrics"]["score_mean"]
        rc = data["metrics"]["root_cause_hit"]
        cats = ["Score juez", "Acierto causa raiz"]
        base_vals = [m["ref_mean"], rc["ref_hits"] / rc["n"]]
        pert_vals = [m["sys_mean"], rc["sys_hits"] / rc["n"]]
        x = np.arange(2)
        w = 0.35
        ax.bar(x - w / 2, base_vals, w, label="base", color=color, alpha=0.55)
        ax.bar(x + w / 2, pert_vals, w, label="perturbado", color=color)
        for i, (bv, pv) in enumerate(zip(base_vals, pert_vals)):
            ax.text(i - w / 2, bv + 0.02, f"{bv:.2f}", ha="center", fontsize=8)
            ax.text(i + w / 2, pv + 0.02, f"{pv:.2f}", ha="center", fontsize=8)
        ax.set_xticks(x)
        ax.set_xticklabels(cats)
        ax.set_ylim(0, 1.15)
        ax.set_title(f"{label}  (n={m['n']})")
        ax.legend(loc="upper right", frameon=False, fontsize=8)

    fig.suptitle("Delta base->perturbado por sistema (BEN-011, mismas 19 preguntas)\n"
                 "ningun sistema colapsa — ver docs/tfg/robustez_v2.md §Z.5 para el hallazgo cualitativo",
                 fontsize=11)
    fig.tight_layout(rect=(0, 0, 1, 0.93))
    p = OUT / "fig8_v2_perturbation.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


# --------------------------------------------------------------------------- #
# Fig 9 — Majority@3 vs Pass@3
# --------------------------------------------------------------------------- #

def fig9_majority_pass(cmp: dict) -> Path:
    mp = cmp["majority_pass_at_3"]
    systems = ["RAG", "MAS-KG"]
    maj = [mp["rag"]["majority_at_3"], mp["mas"]["majority_at_3"]]
    pas = [mp["rag"]["pass_at_3"], mp["mas"]["pass_at_3"]]

    x = np.arange(2)
    w = 0.35
    fig, ax = plt.subplots(figsize=(7.5, 5))
    b1 = ax.bar(x - w / 2, [v * 100 for v in maj], w, label="Majority@3 (>=2/3)", color=C_BASE)
    b2 = ax.bar(x + w / 2, [v * 100 for v in pas], w, label="Pass@3 (>=1/3)", color=C_MAS)
    for bars in (b1, b2):
        for bar in bars:
            ax.text(bar.get_x() + bar.get_width() / 2, bar.get_height() + 1.5,
                    f"{bar.get_height():.0f}%", ha="center", fontsize=9)
    ax.set_xticks(x)
    ax.set_xticklabels(systems)
    ax.set_ylim(0, 105)
    ax.set_ylabel("% de preguntas (n=56)")
    ax.set_title("Majority@3 vs Pass@3 (EoG) — acierto de causa raiz\n"
                 "sobre 3 repeticiones a T=0")
    ax.legend(loc="upper left", frameon=False)
    fig.tight_layout()
    p = OUT / "fig9_v2_majority_pass.png"
    fig.savefig(p, dpi=150)
    plt.close(fig)
    return p


def main() -> None:
    cmp = load_comparison()
    paths = [
        fig6_cliffs_delta(cmp),
        fig7_fp_controls(cmp),
        fig8_perturbation(cmp),
        fig9_majority_pass(cmp),
    ]
    for p in paths:
        if p:
            print(f"[OK] {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
