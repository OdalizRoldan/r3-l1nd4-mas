"""
RAG Baseline — Figures (sub-task 319)
=====================================
Generates the publication figures for the iteration-1 RAG baseline analysis
directly from the FROZEN results JSON. No API/KG calls — pure post-processing,
so it never perturbs the (non-deterministic, T=0) baseline.

Usage:
    uv run python experiments/rag_baseline_figures.py

Outputs PNGs under experiments/figures/:
    fig1_score_vs_hallucination.png  — per-question judge score (±σ) vs halluc rate
    fig2_s4_rep_instability.png      — S4 per-rep RCA instability (the flagship case)
    fig3_blast_f1_valid_subset.png   — blast-F1 with the contaminated questions marked
"""

from __future__ import annotations

import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).parent.parent
DATA = ROOT / "experiments" / "rag_baseline_results.json"
OUT = ROOT / "experiments" / "figures"
OUT.mkdir(parents=True, exist_ok=True)

SCORE = "#4c78a8"   # blue
HALLUC = "#e45756"  # red
OK = "#54a24b"      # green
GREY = "#9c9c9c"

# Blast-F1 is only defined for scenarios + these benchmark categories (see §5).
BLAST_CATS = {"blast_radius", "failure_domain"}


def blast_applicable(r: dict) -> bool:
    return r["kind"] == "scenario" or r["category"] in BLAST_CATS


def main() -> None:
    d = json.loads(DATA.read_text(encoding="utf-8"))
    res = d["results"]
    meta = d["meta"]
    reps = meta.get("reps", "?")

    ids = [r["id"] for r in res]
    scores = [r["aggregate"].get("score_mean", 0.0) for r in res]
    score_sd = [r["aggregate"].get("score_stdev", 0.0) for r in res]
    halluc = [r["aggregate"]["halluc_rate_mean"] for r in res]

    # --- Fig 1: judge score (±σ) vs structural hallucination, per question ----
    x = np.arange(len(ids))
    w = 0.38
    fig, ax = plt.subplots(figsize=(11, 4.6))
    ax.bar(x - w / 2, scores, w, yerr=score_sd, capsize=3,
           label="Judge score (±σ)", color=SCORE)
    ax.bar(x + w / 2, halluc, w,
           label="Structural hallucination rate", color=HALLUC)
    ax.axhline(0.5, ls="--", lw=0.8, color=GREY)
    ax.set_xticks(x)
    ax.set_xticklabels(ids)
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("0–1")
    ax.set_title(f"RAG baseline — judge score (±σ over {reps} reps, T=0) "
                 f"vs structural hallucination, per question")
    ax.legend(loc="upper center", ncol=2, frameon=False)
    fig.tight_layout()
    p1 = OUT / "fig1_score_vs_hallucination.png"
    fig.savefig(p1, dpi=150)
    plt.close(fig)

    # --- Fig 2: S4 per-rep RCA instability (flagship entity-blindness case) ---
    s4 = next(r for r in res if r["id"] == "S4")
    s4_reps = s4["reps"]
    rep_labels = [f"rep {rp['rep']}" for rp in s4_reps]
    rep_scores = [rp["judge"].get("score", 0.0) for rp in s4_reps]
    rep_ok = [bool(rp["judge"].get("root_cause_correct")) for rp in s4_reps]
    # RCA produced per rep (documented in the iter-1 analysis §4).
    rca_text = {1: "PaymentService ✓", 2: "redis-cart ✗", 3: "redis-cart ✗"}
    colors = [OK if ok else HALLUC for ok in rep_ok]

    fig, ax = plt.subplots(figsize=(6.2, 4.6))
    bars = ax.bar(rep_labels, rep_scores, color=colors, width=0.6)
    for rp, b in zip(s4_reps, bars):
        ax.text(b.get_x() + b.get_width() / 2, b.get_height() + 0.02,
                rca_text.get(rp["rep"], ""), ha="center", fontsize=10)
    ax.set_ylim(0, 1.12)
    ax.set_ylabel("Judge score")
    ax.set_title("S4 (PaymentService OOMKilled) — per-rep RCA at T=0\n"
                 "Ground truth: PaymentService · 2 of 3 reps blame redis-cart")
    fig.tight_layout()
    p2 = OUT / "fig2_s4_rep_instability.png"
    fig.savefig(p2, dpi=150)
    plt.close(fig)

    # --- Fig 3: blast-F1 with contaminated (non-applicable) questions marked --
    bf1 = [r["aggregate"]["blast_f1_mean"] for r in res]
    applicable = [blast_applicable(r) for r in res]
    bar_colors = [SCORE if a else GREY for a in applicable]
    fig, ax = plt.subplots(figsize=(11, 4.4))
    bars = ax.bar(x, bf1, color=bar_colors, width=0.6)
    for b, a in zip(bars, applicable):
        if not a:
            b.set_hatch("///")
    valid = [v for v, a in zip(bf1, applicable) if a]
    mean_valid = float(np.mean(valid)) if valid else 0.0
    mean_all = float(np.mean(bf1))
    ax.axhline(mean_valid, ls="--", lw=1.0, color=SCORE,
               label=f"Mean (valid subset, n={len(valid)}) = {mean_valid:.3f}")
    ax.axhline(mean_all, ls=":", lw=1.0, color=GREY,
               label=f"Mean (all, contaminated) = {mean_all:.3f}")
    ax.set_xticks(x)
    ax.set_xticklabels(ids)
    ax.set_ylim(0, 1.08)
    ax.set_ylabel("Blast-radius F1")
    ax.set_title("Blast-radius F1 per question "
                 "(hatched/grey = not a blast-radius query → excluded)")
    ax.legend(loc="upper right", frameon=False)
    fig.tight_layout()
    p3 = OUT / "fig3_blast_f1_valid_subset.png"
    fig.savefig(p3, dpi=150)
    plt.close(fig)

    for p in (p1, p2, p3):
        print(f"[OK] {p.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
