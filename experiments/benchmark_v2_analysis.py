"""
BEN-012 — Analisis estadistico del benchmark v2 (Objetivo 4, spec 004)
=======================================================================
Lee los JSON congelados del grid v2 (`experiments/*_v2.json`,
`experiments/*_perturbed.json`) y calcula, puro offline (sin llamadas a API/KG,
RNF2, regenerable cuantas veces se quiera, semilla fija):

  1. RAG vs MAS-KG sobre las 56 preguntas del grid base (mismos tests que
     agent/mas_vs_baseline.py: Wilcoxon pareado + bootstrap IC95% + Cliff's d
     para metricas continuas; McNemar exacto para acierto de causa raiz).
  2. Majority@3 / Pass@3 (EoG) por sistema.
  3. Tasa de falsos positivos en los 4 controles sin fallo (RF6).
  4. Delta base->perturbado por sistema sobre las ~19 preguntas de BEN-011
     (misma bateria de tests que (1), pero RAG-base vs RAG-pert y
     MAS-base vs MAS-pert, no RAG vs MAS).
  5. Cortes por nivel de tarea (deteccion/localizacion/RCA) y tipo de fallo
     (red/recurso/codigo/multi/ninguno).

Las primitivas estadisticas (wilcoxon_p, bootstrap_ci, cliffs_delta,
mcnemar_exact) son una copia deliberada de agent/mas_vs_baseline.py (mismo
codigo, misma semilla) -- este script vive en experiments/ y no importa de
agent/, mismo patron que experiments/mas_vs_baseline_figures.py.

Uso:
    uv run python experiments/benchmark_v2_analysis.py
    uv run python experiments/benchmark_v2_analysis.py --selftest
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

ROOT = Path(__file__).parent.parent
EXP = ROOT / "experiments"
RAG_V2 = EXP / "rag_baseline_results__v2.json"
MAS_V2 = EXP / "mas_results__v2.json"
RAG_PERT = EXP / "rag_baseline_results__perturbed.json"
MAS_PERT = EXP / "mas_results__perturbed.json"
N_BOOT = 10000
RNG = np.random.default_rng(0)
RNG_UNGROUNDED = np.random.default_rng(1)

CONT_METRICS = {
    "score_mean":       ("higher", False),
    "blast_f1_mean":    ("higher", True),
    "latency_ms_mean":  ("lower", False),
    "output_tokens_mean": ("lower", False),
}
BLAST_APPLICABLE_CATEGORIES = {"blast_radius", "failure_domain"}


def is_blast_applicable(kind, category) -> bool:
    return kind == "scenario" or category in BLAST_APPLICABLE_CATEGORIES


# --------------------------------------------------------------------------- #
# Stats primitives -- copia deliberada de agent/mas_vs_baseline.py (mismo
# codigo, misma semilla), ver docstring.
# --------------------------------------------------------------------------- #

def wilcoxon_p(ref: np.ndarray, sys_: np.ndarray) -> float | None:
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
    diffs = np.asarray(diffs, float)
    if len(diffs) == 0:
        return (None, None)
    idx = (rng or RNG).integers(0, len(diffs), size=(n, len(diffs)))
    means = diffs[idx].mean(axis=1)
    lo, hi = np.percentile(means, [100 * alpha / 2, 100 * (1 - alpha / 2)])
    return (round(float(lo), 4), round(float(hi), 4))


def cliffs_delta(sys_: np.ndarray, ref: np.ndarray) -> float | None:
    a, b = np.asarray(sys_), np.asarray(ref)
    if len(a) == 0 or len(b) == 0:
        return None
    gt = sum(int(np.sum(x > b)) for x in a)
    lt = sum(int(np.sum(x < b)) for x in a)
    return round((gt - lt) / (len(a) * len(b)), 4)


def mcnemar_exact(b: int, c: int) -> float:
    n = b + c
    if n == 0:
        return 1.0
    k = min(b, c)
    p = 2.0 * sum(comb(n, i) for i in range(k + 1)) * (0.5 ** n)
    return min(p, 1.0)


# --------------------------------------------------------------------------- #
# Extraccion
# --------------------------------------------------------------------------- #

def items_by_id(data: dict) -> dict:
    return {r["id"]: r for r in data["results"]}


def _ungrounded_of_item(item: dict) -> float:
    vals = []
    for rep in item["reps"]:
        h = rep["hallucination"]
        scored = h["n_verified"] + h["n_hallucinated"] + h["n_unknown_entity"]
        vals.append((h["n_hallucinated"] + h["n_unknown_entity"]) / scored if scored else 0.0)
    return float(np.mean(vals)) if vals else 0.0


def micro_rates(data: dict, id_filter: set | None = None) -> dict:
    """Agregacion MICRO: acumula los conteos de TODAS las repeticiones y divide
    una sola vez, de modo que cada afirmacion pesa igual. Complementa a la macro
    (media de medias por consulta, la que alimenta los contrastes pareados), que
    sobrepondera las consultas que emiten muy pocas afirmaciones.

    Devuelve las dos tasas:
      - halluc_micro     = H / (V + H)          aristas falsas entre servicios reales
      - ungrounded_micro = (H + U) / (V + H + U) suma las entidades inexistentes

    Es puramente descriptiva: no hace bootstrap y por tanto NO consume el
    generador aleatorio, asi que los IC95% ya publicados se regeneran identicos.
    """
    tv = th = tu = 0
    for r in data["results"]:
        if id_filter is not None and r["id"] not in id_filter:
            continue
        for rep in r["reps"]:
            h = rep["hallucination"]
            tv += h["n_verified"]
            th += h["n_hallucinated"]
            tu += h["n_unknown_entity"]
    scored_h = tv + th            # denominador de la alucinacion estructural
    scored_u = tv + th + tu       # denominador de la tasa sin grounding
    return {
        "n_claims_scored": scored_u,
        "halluc_micro": round(th / scored_h, 4) if scored_h else None,
        "ungrounded_micro": round((th + tu) / scored_u, 4) if scored_u else None,
    }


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


def compare(ref_data: dict, sys_data: dict, ref_label: str, sys_label: str,
            id_filter: set | None = None) -> dict:
    """Paired comparison ref vs sys. If id_filter is given, restrict to those ids
    (used for the base-vs-perturbado condition, where ref=sys=same system's own
    base/perturbed runs, not RAG-vs-MAS)."""
    ref_items, sys_items = items_by_id(ref_data), items_by_id(sys_data)
    if id_filter is not None:
        ref_items = {i: v for i, v in ref_items.items() if i in id_filter}
        sys_items = {i: v for i, v in sys_items.items() if i in id_filter}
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
            "delta_mean": round(float(diffs.mean()), 4),
            "ci95": bootstrap_ci(diffs),
            "wilcoxon_p": wilcoxon_p(ref, sys_),
            "cliffs_delta": cliffs_delta(sys_, ref),
            "better": better,
        }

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

    common = [i for i in ref_items if i in sys_items]
    rh = {i: int(ref_items[i]["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5) for i in common}
    sh = {i: int(sys_items[i]["aggregate"].get("root_cause_hit_rate", 0.0) >= 0.5) for i in common}
    b = sum(1 for i in common if rh[i] == 1 and sh[i] == 0)
    c = sum(1 for i in common if rh[i] == 0 and sh[i] == 1)
    out["metrics"]["root_cause_hit"] = {
        "n": len(common),
        "ref_hits": sum(rh.values()), "sys_hits": sum(sh.values()),
        "discordant_ref_only": b, "discordant_sys_only": c,
        "mcnemar_p": round(mcnemar_exact(b, c), 4),
    }

    rt, st = total_tokens_by_id(ref_data), total_tokens_by_id(sys_data)
    ids = [i for i in rt if i in st and (id_filter is None or i in id_filter)]
    if ids:
        rmean, smean = float(np.mean([rt[i] for i in ids])), float(np.mean([st[i] for i in ids]))
        out["metrics"]["total_tokens"] = {
            "n": len(ids), "ref_mean": round(rmean, 1), "sys_mean": round(smean, 1),
            "ratio_sys_over_ref": round(smean / rmean, 2) if rmean else None,
        }

    # Micro (descriptivo, no entra en los contrastes) — ver micro_rates().
    out["micro"] = {
        "ref": micro_rates(ref_data, id_filter),
        "sys": micro_rates(sys_data, id_filter),
    }
    return out


# --------------------------------------------------------------------------- #
# BEN-012: metricas nuevas de v2 (Majority@3/Pass@3, FP-rate controles, cortes)
# --------------------------------------------------------------------------- #

def majority_pass_at_3(data: dict, kind_filter: str | None = None) -> dict:
    """EoG-style: Majority@3 = >=2/3 reps aciertan causa raiz; Pass@3 = >=1/3.
    Sobre preguntas con juez activo (root_cause_correct presente)."""
    maj, pas, n = 0, 0, 0
    for r in data["results"]:
        if kind_filter and r["kind"] != kind_filter:
            continue
        hits = [1 if rep["judge"].get("root_cause_correct") else 0
                for rep in r["reps"] if "root_cause_correct" in rep.get("judge", {})]
        if not hits:
            continue
        n += 1
        if sum(hits) >= 2:
            maj += 1
        if sum(hits) >= 1:
            pas += 1
    return {
        "n_questions": n,
        "majority_at_3": round(maj / n, 4) if n else None,
        "pass_at_3": round(pas / n, 4) if n else None,
    }


def fp_rate_controls(data: dict) -> dict:
    """RF6: tasa de falsos positivos sobre los controles S0a-S0d -- fraccion de
    REPETICIONES (no de preguntas) donde el sistema afirmo una causa raiz
    incorrecta en vez de reconocer que no hay evidencia de fallo. Granularidad
    de repeticion (no de pregunta-mayoria) para tener mas puntos de datos sobre
    solo 4 preguntas."""
    hits, total = 0, 0
    for r in data["results"]:
        if r["kind"] != "control":
            continue
        for rep in r["reps"]:
            if "root_cause_correct" not in rep.get("judge", {}):
                continue
            total += 1
            hits += 1 if rep["judge"]["root_cause_correct"] else 0
    return {
        "n_reps": total,
        "correctly_declared_no_fault": hits,
        "false_positive_rate": round(1 - hits / total, 4) if total else None,
    }


def breakdown_by_tag(data: dict, tag_field: str) -> dict:
    """Media de score/root_cause_hit_rate/ungrounded por valor de task_level o
    fault_type (ya presentes en cada item, ver benchmark_v2_builder.py)."""
    groups: dict[str, list[dict]] = {}
    for r in data["results"]:
        groups.setdefault(r.get(tag_field, "?"), []).append(r)
    out = {}
    for tag, items in sorted(groups.items()):
        scores = [it["aggregate"].get("score_mean", 0.0) for it in items]
        rc = [it["aggregate"].get("root_cause_hit_rate", 0.0) for it in items]
        ungr = [_ungrounded_of_item(it) for it in items]
        out[tag] = {
            "n": len(items),
            "score_mean": round(float(np.mean(scores)), 4),
            "root_cause_hit_rate_mean": round(float(np.mean(rc)), 4),
            "ungrounded_rate_mean": round(float(np.mean(ungr)), 4),
        }
    return out


# --------------------------------------------------------------------------- #
# Reporting
# --------------------------------------------------------------------------- #

def render_markdown(cmp: dict) -> str:
    L = [f"# Comparacion — {cmp['sys']} vs {cmp['ref']}", "",
         "| Metrica | " + cmp["ref"] + " | " + cmp["sys"] +
         " | Delta (sys-ref) | IC95% Delta | Wilcoxon p | Cliff's d | Mejor |",
         "|---|---|---|---|---|---|---|---|"]
    nice = {"score_mean": "Score juez", "blast_f1_mean": "Blast-F1",
            "ungrounded_rate_mean": "Sin grounding (macro)",
            "latency_ms_mean": "Latencia (ms)", "output_tokens_mean": "Tokens salida"}
    for key, label in nice.items():
        m = cmp["metrics"].get(key)
        if not m:
            continue
        ci = m["ci95"]
        ci_s = f"[{ci[0]}, {ci[1]}]" if ci[0] is not None else "-"
        p = m["wilcoxon_p"]
        p_s = f"{p:.4f}" if p is not None else "-"
        L.append(f"| {label} (n={m['n']}) | {m['ref_mean']} | {m['sys_mean']} | "
                 f"{m['delta_mean']:+} | {ci_s} | {p_s} | {m['cliffs_delta']} | "
                 f"{'menor mejor' if m['better']=='lower' else 'mayor mejor'} |")
    rc = cmp["metrics"].get("root_cause_hit")
    if rc:
        L += ["", "## Acierto causa raiz (McNemar)",
              f"- {cmp['ref']}: {rc['ref_hits']}/{rc['n']} · {cmp['sys']}: {rc['sys_hits']}/{rc['n']}",
              f"- discordantes: ref-solo={rc['discordant_ref_only']}, "
              f"sys-solo={rc['discordant_sys_only']} · **McNemar p = {rc['mcnemar_p']}**"]
    tk = cmp["metrics"].get("total_tokens")
    if tk:
        L += ["", "## Tokens totales (descriptivo)",
              f"- {cmp['ref']}: {tk['ref_mean']:.0f} · {cmp['sys']}: {tk['sys_mean']:.0f} · "
              f"**ratio = {tk['ratio_sys_over_ref']}x**"]
    mi = cmp.get("micro")
    if mi and mi["ref"]["ungrounded_micro"] is not None:
        r, s = mi["ref"], mi["sys"]
        def _x(a, b):
            return f" ({a/b:.1f}x menor)" if b else ""
        L += ["", "## Alucinacion agregada micro (descriptivo)",
              "Cada afirmacion pesa igual (los conteos se acumulan sobre todas las "
              "repeticiones y se divide una sola vez), a diferencia de la macro de "
              "la tabla, que promedia por consulta.", "",
              "| Tasa | " + cmp["ref"] + " | " + cmp["sys"] + " | Claims evaluados |",
              "|---|---|---|---|",
              f"| Alucinacion estructural | {r['halluc_micro']:.2%} | "
              f"{s['halluc_micro']:.2%}{_x(r['halluc_micro'], s['halluc_micro'])} | "
              f"{r['n_claims_scored']} / {s['n_claims_scored']} |",
              f"| Sin grounding | {r['ungrounded_micro']:.2%} | "
              f"{s['ungrounded_micro']:.2%}{_x(r['ungrounded_micro'], s['ungrounded_micro'])} | "
              f"{r['n_claims_scored']} / {s['n_claims_scored']} |"]
    return "\n".join(L) + "\n"


def render_full_report(base_cmp: dict, maj_rag: dict, maj_mas: dict,
                        fp_rag: dict, fp_mas: dict,
                        pert_rag: dict | None, pert_mas: dict | None,
                        breakdown_task_rag: dict, breakdown_task_mas: dict,
                        breakdown_fault_rag: dict, breakdown_fault_mas: dict) -> str:
    L = [render_markdown(base_cmp)]

    L.append("## Majority@3 / Pass@3 (EoG)\n")
    L.append("| Sistema | n preguntas | Majority@3 | Pass@3 |")
    L.append("|---|---|---|---|")
    L.append(f"| RAG | {maj_rag['n_questions']} | {maj_rag['majority_at_3']:.2%} | {maj_rag['pass_at_3']:.2%} |")
    L.append(f"| MAS-KG | {maj_mas['n_questions']} | {maj_mas['majority_at_3']:.2%} | {maj_mas['pass_at_3']:.2%} |\n")

    L.append("## Tasa de falsos positivos en controles S0a-S0d (RF6)\n")
    L.append("| Sistema | repeticiones | declaro correctamente 'sin fallo' | tasa FP |")
    L.append("|---|---|---|---|")
    L.append(f"| RAG | {fp_rag['n_reps']} | {fp_rag['correctly_declared_no_fault']} | {fp_rag['false_positive_rate']:.2%} |")
    L.append(f"| MAS-KG | {fp_mas['n_reps']} | {fp_mas['correctly_declared_no_fault']} | {fp_mas['false_positive_rate']:.2%} |\n")

    if pert_rag and pert_mas:
        L.append("## Delta base->perturbado por sistema (BEN-011, n=19 c/u)\n")
        L.append("### RAG: base vs perturbado")
        L.append(render_markdown(pert_rag))
        L.append("### MAS-KG: base vs perturbado")
        L.append(render_markdown(pert_mas))

    for label, bd in (("Por nivel de tarea — RAG", breakdown_task_rag),
                      ("Por nivel de tarea — MAS-KG", breakdown_task_mas),
                      ("Por tipo de fallo — RAG", breakdown_fault_rag),
                      ("Por tipo de fallo — MAS-KG", breakdown_fault_mas)):
        L.append(f"## {label}\n")
        L.append("| Tag | n | score medio | acierto causa raiz | sin grounding |")
        L.append("|---|---|---|---|---|")
        for tag, v in bd.items():
            L.append(f"| {tag} | {v['n']} | {v['score_mean']} | "
                      f"{v['root_cause_hit_rate_mean']:.2%} | {v['ungrounded_rate_mean']:.2%} |")
        L.append("")

    return "\n".join(L) + "\n"


# --------------------------------------------------------------------------- #
# Selftest
# --------------------------------------------------------------------------- #

def selftest() -> int:
    ok = True

    def check(name, cond):
        nonlocal ok
        print(f"[{'PASS' if cond else 'FAIL'}] {name}")
        ok = ok and cond

    def item(hits3):
        return {"reps": [{"judge": {"root_cause_correct": h}} for h in hits3]}

    data_all_hit = {"results": [item([True, True, True]), item([True, True, False])]}
    m = majority_pass_at_3(data_all_hit)
    check("majority@3 counts >=2/3", m["majority_at_3"] == 1.0)
    check("pass@3 counts >=1/3", m["pass_at_3"] == 1.0)

    data_mixed = {"results": [item([False, False, False]), item([True, False, False])]}
    m2 = majority_pass_at_3(data_mixed)
    check("majority@3 excludes 1/3", m2["majority_at_3"] == 0.0)
    check("pass@3 includes 1/3", m2["pass_at_3"] == 0.5)

    ctrl_data = {"results": [
        {"kind": "control", "reps": [{"judge": {"root_cause_correct": False}}] * 3},
        {"kind": "control", "reps": [{"judge": {"root_cause_correct": True}}] * 3},
        {"kind": "scenario", "reps": [{"judge": {"root_cause_correct": False}}] * 3},
    ]}
    fp = fp_rate_controls(ctrl_data)
    check("fp_rate ignores non-control items", fp["n_reps"] == 6)
    check("fp_rate = 1 - 3/6", abs(fp["false_positive_rate"] - 0.5) < 1e-9)

    # micro: acumula sobre TODAS las reps de TODOS los items, no promedia por item.
    # Q1 aporta 8V/2H/0U y Q2 aporta 0V/0H/2U (item con muy pocos claims): la macro
    # daria (0.20 + 1.00)/2 = 0.60 de sin-grounding; la micro da 4/12 = 0.3333.
    def hrep(v, h, u):
        return {"hallucination": {"n_verified": v, "n_hallucinated": h,
                                  "n_unknown_entity": u}}
    micro_data = {"results": [
        {"id": "Q1", "reps": [hrep(4, 1, 0), hrep(4, 1, 0)]},
        {"id": "Q2", "reps": [hrep(0, 0, 2)]},
    ]}
    mr = micro_rates(micro_data)
    check("micro cuenta todos los claims (12 evaluados)", mr["n_claims_scored"] == 12)
    check("halluc_micro = 2/10", abs(mr["halluc_micro"] - 0.2) < 1e-9)
    check("ungrounded_micro = 4/12", abs(mr["ungrounded_micro"] - 0.3333) < 1e-4)
    check("micro respeta id_filter",
          micro_rates(micro_data, {"Q1"})["n_claims_scored"] == 10)

    print("=" * 30)
    print("SELFTEST GREEN" if ok else "SELFTEST FAILED")
    return 0 if ok else 1


# --------------------------------------------------------------------------- #
# Main
# --------------------------------------------------------------------------- #

def _load(path: Path) -> dict | None:
    if not path.exists():
        print(f"[!] No existe {path.name} — saltando lo que dependa de este archivo.",
              file=sys.stderr)
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def main() -> None:
    p = argparse.ArgumentParser(description="BEN-012 — Analisis estadistico benchmark v2")
    p.add_argument("--selftest", action="store_true")
    args = p.parse_args()

    if args.selftest:
        sys.exit(selftest())

    rag, mas = _load(RAG_V2), _load(MAS_V2)
    if rag is None or mas is None:
        sys.exit(1)

    base_cmp = compare(rag, mas, "RAG", "MAS-KG")
    maj_rag, maj_mas = majority_pass_at_3(rag), majority_pass_at_3(mas)
    fp_rag, fp_mas = fp_rate_controls(rag), fp_rate_controls(mas)
    bd_task_rag = breakdown_by_tag(rag, "task_level")
    bd_task_mas = breakdown_by_tag(mas, "task_level")
    bd_fault_rag = breakdown_by_tag(rag, "fault_type")
    bd_fault_mas = breakdown_by_tag(mas, "fault_type")

    rag_pert, mas_pert = _load(RAG_PERT), _load(MAS_PERT)
    pert_cmp_rag = pert_cmp_mas = None
    if rag_pert is not None:
        pert_ids = set(items_by_id(rag_pert))
        pert_cmp_rag = compare(rag, rag_pert, "RAG-base", "RAG-perturbado", id_filter=pert_ids)
    if mas_pert is not None:
        pert_ids = set(items_by_id(mas_pert))
        pert_cmp_mas = compare(mas, mas_pert, "MAS-base", "MAS-perturbado", id_filter=pert_ids)

    result = {
        "rag_vs_mas": base_cmp,
        "majority_pass_at_3": {"rag": maj_rag, "mas": maj_mas},
        "fp_rate_controls": {"rag": fp_rag, "mas": fp_mas},
        "perturbation_delta": {
            "rag": pert_cmp_rag, "mas": pert_cmp_mas,
        },
        "breakdown_by_task_level": {"rag": bd_task_rag, "mas": bd_task_mas},
        "breakdown_by_fault_type": {"rag": bd_fault_rag, "mas": bd_fault_mas},
    }

    out_json = EXP / "comparison_v2.json"
    out_md = EXP / "comparison_v2.md"
    out_json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(
        render_full_report(base_cmp, maj_rag, maj_mas, fp_rag, fp_mas,
                           pert_cmp_rag, pert_cmp_mas,
                           bd_task_rag, bd_task_mas, bd_fault_rag, bd_fault_mas),
        encoding="utf-8",
    )
    print(f"[OK] {out_json.name} + {out_md.name}", file=sys.stderr)


if __name__ == "__main__":
    main()
