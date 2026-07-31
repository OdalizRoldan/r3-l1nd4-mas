"""
EVAL-010/011 — Comparación estadística MAS-KG vs RAG baseline (Objetivo 4)
=========================================================================
Lee `experiments/rag_baseline_results.json` y `experiments/mas_results.json` (mismo
esquema), **empareja por `id` de pregunta**, y calcula tests pareados de significancia +
tamaños de efecto + intervalos de confianza. **Pura estadística sobre JSON congelados — sin
llamadas a API/KG** (RNF2); regenerable cuantas veces se quiera.

Tests:
  - Métricas continuas (alucinación, blast-F1, score del juez, latencia): **Wilcoxon
    signed-rank** (pareado, scipy) + **bootstrap IC95%** de la diferencia media + **Cliff's
    δ** (tamaño de efecto).
  - Acierto causa raíz (binario pareado): **McNemar exacto**.
  - Tokens: descriptivo (media + ratio) — el MAS será más caro, es resultado reportable.

Uso:
  uv run python agent/mas_vs_baseline.py                 # MAS full vs baseline
  uv run python agent/mas_vs_baseline.py --ablations     # full vs cada ablation
  uv run python agent/mas_vs_baseline.py --selftest      # valida la estadística (datos sintéticos)
"""

from __future__ import annotations

import argparse
import json
import sys
from math import comb
from pathlib import Path

import numpy as np

for _stream in (sys.stdout, sys.stderr):
    if hasattr(_stream, "reconfigure"):
        _stream.reconfigure(encoding="utf-8")

REPO_ROOT = Path(__file__).parent.parent
EXP = REPO_ROOT / "experiments"
BASELINE_JSON = EXP / "rag_baseline_results.json"
MAS_JSON = EXP / "mas_results.json"
N_BOOT = 10000
RNG = np.random.default_rng(0)   # fixed seed -> reproducible CIs
# RNG propio para ungrounded_rate: las metricas originales siguen consumiendo el stream
# de seed 0 en el MISMO orden, asi los CIs ya publicados en comparison*.json se regeneran
# byte-identicos aunque la metrica nueva tambien haga bootstrap.
RNG_UNGROUNDED = np.random.default_rng(1)

# metric key in aggregate -> ("higher"|"lower" is better, only over blast subset?)
CONT_METRICS = {
    "halluc_rate_mean": ("lower", False),
    "blast_f1_mean":    ("higher", True),
    "score_mean":       ("higher", False),
    "latency_ms_mean":  ("lower", False),
}

# Blast-F1 is only semantically defined for impact-set questions. Recomputed from
# kind/category (mirror of rag_eval_runner) rather than a stored field, so it works on the
# frozen baseline JSON too (which predates the `blast_applicable` per-item field).
BLAST_APPLICABLE_CATEGORIES = {"blast_radius", "failure_domain"}


def is_blast_applicable(kind, category) -> bool:
    return kind == "scenario" or category in BLAST_APPLICABLE_CATEGORIES


# --------------------------------------------------------------------------- #
# Stats primitives (transparent; scipy only for Wilcoxon)
# --------------------------------------------------------------------------- #

def wilcoxon_p(ref: np.ndarray, sys_: np.ndarray) -> float | None:
    """Two-sided Wilcoxon signed-rank p-value (paired). None if undefined."""
    d = np.asarray(sys_, float) - np.asarray(ref, float)
    if len(d) == 0 or np.allclose(d, 0):
        return None
    try:
        from scipy.stats import wilcoxon
        return float(wilcoxon(sys_, ref).pvalue)
    except Exception as e:  # noqa: BLE001
        print(f"[warn] wilcoxon unavailable ({e}); p=None", file=sys.stderr)
        return None


def bootstrap_ci(diffs: np.ndarray, n: int = N_BOOT, alpha: float = 0.05,
                 rng: np.random.Generator | None = None) -> tuple:
    """Percentile bootstrap CI of the MEAN of paired differences."""
    diffs = np.asarray(diffs, float)
    if len(diffs) == 0:
        return (None, None)
    idx = (rng or RNG).integers(0, len(diffs), size=(n, len(diffs)))
    means = diffs[idx].mean(axis=1)
    lo, hi = np.percentile(means, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return (round(float(lo), 4), round(float(hi), 4))


def cliffs_delta(sys_: np.ndarray, ref: np.ndarray) -> float | None:
    """Cliff's δ = P(sys>ref) − P(sys<ref) ∈ [−1,1]. Sign follows sys vs ref."""
    a, b = np.asarray(sys_), np.asarray(ref)
    if len(a) == 0 or len(b) == 0:
        return None
    gt = sum(int(np.sum(x > b)) for x in a)
    lt = sum(int(np.sum(x < b)) for x in a)
    return round((gt - lt) / (len(a) * len(b)), 4)


def mcnemar_exact(b: int, c: int) -> float:
    """Two-sided exact McNemar p-value on discordant counts b, c."""
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = 2.0 * sum(comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(p, 1.0)


# --------------------------------------------------------------------------- #
# Extraction + comparison
# --------------------------------------------------------------------------- #

def items_by_id(data: dict) -> dict:
    return {r["id"]: r for r in data["results"]}


def _ungrounded_of_item(item: dict) -> float:
    """Media entre reps de (aristas falsas + servicios inexistentes) / claims resolubles.
    Recalculada desde los verdicts por rep porque los JSON congelados son anteriores a la
    clave `ungrounded_rate_mean` del aggregate — tratamiento uniforme viejo/nuevo."""
    vals = []
    for rep in item["reps"]:
        h = rep["hallucination"]
        scored = h["n_verified"] + h["n_hallucinated"] + h["n_unknown_entity"]
        vals.append((h["n_hallucinated"] + h["n_unknown_entity"]) / scored if scored else 0.0)
    return float(np.mean(vals)) if vals else 0.0


def micro_ungrounded(data: dict) -> float | None:
    """(falsas + inexistentes) / claims resolubles, agregado sobre todas las reps."""
    th = tu = tv = 0
    for r in data["results"]:
        for rep in r["reps"]:
            h = rep["hallucination"]
            tv += h["n_verified"]
            th += h["n_hallucinated"]
            tu += h["n_unknown_entity"]
    scored = tv + th + tu
    return round((th + tu) / scored, 4) if scored else None


def total_tokens_by_id(data: dict) -> dict:
    out = {}
    for r in data["results"]:
        out[r["id"]] = float(np.mean(
            [rep["input_tokens"] + rep["output_tokens"] for rep in r["reps"]]))
    return out


def _paired(ref_items, sys_items, key, only_blast):
    ids = [i for i in ref_items if i in sys_items]
    if only_blast:
        ids = [i for i in ids
               if is_blast_applicable(ref_items[i].get("kind"), ref_items[i].get("category"))]
    ref = np.array([ref_items[i]["aggregate"].get(key, 0.0) for i in ids], float)
    sys_ = np.array([sys_items[i]["aggregate"].get(key, 0.0) for i in ids], float)
    return ids, ref, sys_


def compare(ref_data: dict, sys_data: dict, ref_label: str, sys_label: str) -> dict:
    ref_items, sys_items = items_by_id(ref_data), items_by_id(sys_data)
    out: dict = {"ref": ref_label, "sys": sys_label, "metrics": {}}

    for key, (better, only_blast) in CONT_METRICS.items():
        ids, ref, sys_ = _paired(ref_items, sys_items, key, only_blast)
        if len(ids) == 0:
            continue
        diffs = sys_ - ref
        out["metrics"][key] = {
            "n": len(ids),
            "ref_mean": round(float(ref.mean()), 4),
            "sys_mean": round(float(sys_.mean()), 4),
            "delta_mean": round(float(diffs.mean()), 4),       # sys − ref
            "ci95": bootstrap_ci(diffs),
            "wilcoxon_p": wilcoxon_p(ref, sys_),
            "cliffs_delta": cliffs_delta(sys_, ref),
            "better": better,
        }

    # Ungrounded rate (pareada, recomputada desde verdicts; RNG propio — ver arriba)
    u_ids = [i for i in ref_items if i in sys_items]
    if u_ids:
        u_ref = np.array([_ungrounded_of_item(ref_items[i]) for i in u_ids], float)
        u_sys = np.array([_ungrounded_of_item(sys_items[i]) for i in u_ids], float)
        u_diffs = u_sys - u_ref
        out["metrics"]["ungrounded_rate_mean"] = {
            "n": len(u_ids),
            "ref_mean": round(float(u_ref.mean()), 4),
            "sys_mean": round(float(u_sys.mean()), 4),
            "delta_mean": round(float(u_diffs.mean()), 4),
            "ci95": bootstrap_ci(u_diffs, rng=RNG_UNGROUNDED),
            "wilcoxon_p": wilcoxon_p(u_ref, u_sys),
            "cliffs_delta": cliffs_delta(u_sys, u_ref),
            "better": "lower",
        }

    # Root-cause hit (binary, paired) -> McNemar
    common = [i for i in ref_items if i in sys_items]
    rh = {i: int(ref_items[i]["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5) for i in common}
    sh = {i: int(sys_items[i]["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5) for i in common}
    b = sum(1 for i in common if rh[i] == 1 and sh[i] == 0)   # ref hit, sys miss
    c = sum(1 for i in common if rh[i] == 0 and sh[i] == 1)   # ref miss, sys hit
    out["metrics"]["root_cause_hit"] = {
        "n": len(common),
        "ref_hits": sum(rh.values()), "sys_hits": sum(sh.values()),
        "discordant_ref_only": b, "discordant_sys_only": c,
        "mcnemar_p": round(mcnemar_exact(b, c), 4),
    }

    # Tokens (descriptive)
    rt, st = total_tokens_by_id(ref_data), total_tokens_by_id(sys_data)
    ids = [i for i in rt if i in st]
    if ids:
        rmean = float(np.mean([rt[i] for i in ids]))
        smean = float(np.mean([st[i] for i in ids]))
        out["metrics"]["total_tokens"] = {
            "n": len(ids), "ref_mean": round(rmean, 1), "sys_mean": round(smean, 1),
            "ratio_sys_over_ref": round(smean / rmean, 2) if rmean else None,
        }
    # Micro hallucination (descriptive, from summaries if present)
    out["micro"] = {
        "ref_halluc_micro": ref_data.get("summary", {}).get("halluc_rate_micro"),
        "sys_halluc_micro": sys_data.get("summary", {}).get("halluc_rate_micro"),
        "ref_ungrounded_micro": micro_ungrounded(ref_data),
        "sys_ungrounded_micro": micro_ungrounded(sys_data),
    }
    return out


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #

def render_markdown(cmp: dict) -> str:
    L = [f"# Comparación — {cmp['sys']} vs {cmp['ref']}", "",
         "| Métrica | " + cmp["ref"] + " | " + cmp["sys"] +
         " | Δ (sys−ref) | IC95% Δ | Wilcoxon p | Cliff's δ | Mejor |",
         "|---|---|---|---|---|---|---|---|"]
    nice = {"halluc_rate_mean": "Alucinación (macro)",
            "ungrounded_rate_mean": "Sin grounding (macro)",
            "blast_f1_mean": "Blast-F1",
            "score_mean": "Score juez", "latency_ms_mean": "Latencia (ms)"}
    for key, label in nice.items():
        m = cmp["metrics"].get(key)
        if not m:
            continue
        ci = m["ci95"]
        ci_s = f"[{ci[0]}, {ci[1]}]" if ci[0] is not None else "—"
        p = m["wilcoxon_p"]
        p_s = f"{p:.4f}" if p is not None else "—"
        L.append(f"| {label} (n={m['n']}) | {m['ref_mean']} | {m['sys_mean']} | "
                 f"{m['delta_mean']:+} | {ci_s} | {p_s} | {m['cliffs_delta']} | "
                 f"{'↓ mejor' if m['better']=='lower' else '↑ mejor'} |")

    rc = cmp["metrics"].get("root_cause_hit")
    if rc:
        L += ["", "## Acierto causa raíz (McNemar)",
              f"- baseline: {rc['ref_hits']}/{rc['n']} · MAS: {rc['sys_hits']}/{rc['n']}",
              f"- discordantes: ref-solo={rc['discordant_ref_only']}, "
              f"sys-solo={rc['discordant_sys_only']} · **McNemar p = {rc['mcnemar_p']}**"]
    tk = cmp["metrics"].get("total_tokens")
    if tk:
        L += ["", "## Tokens (descriptivo)",
              f"- baseline: {tk['ref_mean']:.0f} · MAS: {tk['sys_mean']:.0f} · "
              f"**ratio MAS/baseline = {tk['ratio_sys_over_ref']}×**"]
    mic = cmp.get("micro", {})
    if mic.get("ref_halluc_micro") is not None:
        L += ["", "## Alucinación estructural (micro, descriptivo)",
              f"- baseline: {mic['ref_halluc_micro']:.2%} · MAS: {mic['sys_halluc_micro']:.2%}"]
    if mic.get("ref_ungrounded_micro") is not None:
        L += [f"- sin grounding (aristas falsas + servicios inexistentes) — "
              f"baseline: {mic['ref_ungrounded_micro']:.2%} · "
              f"MAS: {mic['sys_ungrounded_micro']:.2%}"]
    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
# Self-test (validates the stats on synthetic data; no files needed)
# --------------------------------------------------------------------------- #

def selftest() -> int:
    ok = True

    def check(name, cond):
        nonlocal ok
        print(f"[{'PASS' if cond else 'FAIL'}] {name}")
        ok = ok and cond

    # MAS clearly lower hallucination than baseline -> Wilcoxon small p, Cliff's δ negative
    ref = np.array([0.4, 0.3, 0.5, 0.2, 0.6, 0.35, 0.45, 0.25, 0.55, 0.3, 0.4, 0.5])
    sys_ = ref - 0.2
    p = wilcoxon_p(ref, sys_)
    check("wilcoxon detects shift (p<0.01)", p is not None and p < 0.01)
    check("cliffs_delta negative (sys<ref)", cliffs_delta(sys_, ref) < 0)
    lo, hi = bootstrap_ci(sys_ - ref)
    check("bootstrap CI of Δ is below 0", hi < 0)
    # identical -> undefined wilcoxon
    check("wilcoxon None on identical", wilcoxon_p(ref, ref) is None)
    # McNemar: 0 vs 6 discordant -> significant; 3 vs 3 -> not
    check("mcnemar significant (0,8)", mcnemar_exact(0, 8) < 0.05)
    check("mcnemar ns (3,3)", mcnemar_exact(3, 3) > 0.05)
    check("mcnemar p=1 when no discordance", mcnemar_exact(0, 0) == 1.0)
    # ungrounded: 1 verificado, 1 arista falsa, 2 servicios inexistentes -> 3/4
    item = {"reps": [{"hallucination":
                      {"n_verified": 1, "n_hallucinated": 1, "n_unknown_entity": 2}}]}
    check("ungrounded_rate cuenta unknown_entity (3/4)",
          abs(_ungrounded_of_item(item) - 0.75) < 1e-9)
    check("micro_ungrounded idem", micro_ungrounded({"results": [item]}) == 0.75)

    print("=" * 30)
    print("SELFTEST GREEN" if ok else "SELFTEST FAILED")
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def _load(path: Path) -> dict | None:
    if not path.exists():
        print(f"[!] No existe {path.name} — corre la evaluación primero "
              f"(ver specs/002-evaluacion/tasks.md).", file=sys.stderr)
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description="MAS vs baseline — comparación estadística")
    p.add_argument("--mas", default=str(MAS_JSON), help="JSON del MAS (full)")
    p.add_argument("--baseline", default=str(BASELINE_JSON))
    p.add_argument("--ablations", action="store_true",
                   help="Comparar MAS full vs cada ablation en vez de vs baseline")
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args()

    if args.selftest:
        sys.exit(selftest())

    comparisons: list[dict] = []
    if args.ablations:
        full = _load(Path(args.mas))
        if full is None:
            sys.exit(1)
        for tag in ("single-agent", "no-counterfactual", "no-memory"):
            abl = _load(EXP / f"mas_results_{tag}.json")
            if abl is None:
                continue
            comparisons.append(compare(full, abl, "mas-full", f"mas-{tag}"))
    else:
        base = _load(Path(args.baseline))
        mas = _load(Path(args.mas))
        if base is None or mas is None:
            sys.exit(1)
        comparisons.append(compare(base, mas, "baseline", "mas-kg"))

    out_json = EXP / ("comparison_ablations.json" if args.ablations else "comparison.json")
    out_md = EXP / ("comparison_ablations.md" if args.ablations else "comparison_report.md")
    out_json.write_text(json.dumps(comparisons, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text("\n\n".join(render_markdown(c) for c in comparisons), encoding="utf-8")
    print(f"[OK] {out_json.name} + {out_md.name}", file=sys.stderr)
    for c in comparisons:
        print("\n" + render_markdown(c))


if __name__ == "__main__":
    main()
