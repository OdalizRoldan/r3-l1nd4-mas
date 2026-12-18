"""Arms A8 and A8b on every case of a dataset (RE2 by default, RE3), no LLM (spec 008 RCE-007, E0b).

A8 is the L0 pre-ranking of the case's cache (``prerank``); A8b is the same ranking with
the services L3 rejects removed (``agent_v2.validation.consistency.a8b_ranking``). Both
were measured on the 30 RE2-OB dev cases by ``agent_v2.validation.dev_report``
(RCE-008, RCE-041); this module runs the same functions on all cases of a variant, with
the frozen L3 configuration of ``config/v2/arms.yaml``:

- L3 mode per case from the cache (``select_mode``): trace mode with strict ``G_obs`` and
  ``tol_s`` (15 s) when the cache has traces (RE2-OB, RE2-TT); fallback mode with
  ``tol_fallback_s`` (30 s) otherwise (RE2-SS), on the system's declared KG topology when
  a KG export exists, else on no topology (RE2-SS until RCE-040: only "no anomaly on h"
  can reject). The mode and topology are recorded per case. ``tol`` is chosen by
  ``agent_v2.runner.l3_tol``, the same function the LLM arms use.
- A missing or unreadable cache is an error and counts as a miss in
  ``overall_errors_as_miss`` (the primary view), as for every other method.

The L3 check reads ``G_obs`` and onsets from the cache only; no Memgraph connection is
used. Output, one file per arm and dataset, in the layout of the other baselines:
``experiments/v2/baselines/<dataset>/{a8,a8b}.json`` (overall, per split, per fault,
per case), with ``<dataset>`` = ``re2-ob`` etc. or ``re3-ob`` etc. for ``--dataset RE3``;
the summary is ``a8_summary.json`` for RE2 (unchanged) and ``a8_summary_re3.json`` for
RE3. With ``--manifest`` every cache file is checked against its sha256 first.

``--variant`` picks the L0 cache variant (``agent_v2.evidence.params.VARIANTS``). ``main``
(600/600 s) writes the files above; any other variant writes ``{a8,a8b}_<variant>.json`` and
``a8_summary[_re3]_<variant>.json`` next to them, never overwriting the ``main`` files. Those
add an ``l0_window`` block (anomalous entities per window, L3 verdict on the A8 and A8b
top-1 and on every anomalous candidate), the quantities of interest on the healthy controls
(``control360``, RCE-024): A8 has no "no incident" output, and the hits of a control are
scored against the label of the injection that follows the window, not against a fault in
it. The variant summary also re-scores the ``main`` A8/A8b files on the same cases
(window-length effect, ``case360`` vs ``main``).

  uv run python -m agent_v2.baselines.a8_all --cache-root <root> --variant main \
      --manifest <re2_main_manifest.json>
  uv run python -m agent_v2.baselines.a8_all --dataset RE3 --variant main \
      --manifest experiments/v2/l0_cache/re3_main_manifest.json
  uv run python -m agent_v2.baselines.a8_all --cache-root <root> --variant control360 \
      --manifest experiments/v2/l0_cache/re2_control360_manifest.json
"""
from __future__ import annotations

import argparse
import csv
import datetime as dt
import json
import subprocess
import statistics
import time
from collections import Counter
from pathlib import Path

import yaml

from agent_v2.evidence.cache import CACHE_ROOT, REPO, file_sha256
from agent_v2.evidence.params import VARIANTS
from agent_v2.runner import ARMS_YAML, l3_tol
from agent_v2.scoring.rcaeval_metrics import hits_at, summarize
from agent_v2.validation.consistency import (CONFIRMED, INCONCLUSIVE, REJECTED, a8b_ranking,
                                             check_cached, declared_edges_for, select_mode)

OUT_ROOT = REPO / "experiments" / "v2" / "baselines"
MISS = [0, 0, 0, 0, 0]


def dataset_dir(dataset: str, system: str) -> str:
    """Output folder of a (dataset, system): ``re2-ob``, ``re3-tt``..."""
    return f"{dataset.lower()}-{system.lower()}"


def summary_name(dataset: str, variant: str = "main") -> str:
    base = "a8_summary" if dataset == "RE2" else f"a8_summary_{dataset.lower()}"
    return f"{base}.json" if variant == "main" else f"{base}_{variant}.json"


def arm_file(arm: str, variant: str = "main") -> str:
    """Per-arm output file: ``a8.json`` for ``main``, ``a8_<variant>.json`` otherwise."""
    return f"{arm}.json" if variant == "main" else f"{arm}_{variant}.json"


VERDICTS = (CONFIRMED, INCONCLUSIVE, REJECTED)


def _git_head() -> str | None:
    try:
        return subprocess.run(["git", "rev-parse", "HEAD"], cwd=REPO, capture_output=True,
                              text=True, check=True).stdout.strip()
    except Exception:  # noqa: BLE001 - provenance only
        return None


def _portable(p: Path | None) -> str | None:
    """Path as recorded in committed JSON: repo-relative from ``experiments/`` on, or the
    bare file name; never a machine-specific absolute path (the sha256 identifies it)."""
    if p is None:
        return None
    parts = Path(p).resolve().parts
    if "experiments" in parts:
        return "/".join(parts[parts.index("experiments"):])
    return Path(p).name


def run_case(row: dict, cache: dict, l3_cfg: dict, declared) -> dict:
    """A8 and A8b on one case, plus the L3 verdict on the true service (diagnostics)."""
    true, g = row["service"], l3_cfg["g_variant"]
    tol = l3_tol(l3_cfg, cache)
    decl = declared if select_mode(cache)["mode"] != "trace" else None
    sel = select_mode(cache, g, decl)
    rank = [x["service"] for x in cache["prerank"]]
    rank_b = a8b_ranking(cache, tol, g, decl)
    v = check_cached(true, cache, tol, g, decl)
    wrong = [s for s in cache["anomalous_candidates"] if s != true]
    wrong_rej = sum(check_cached(s, cache, tol, g, decl).status == REJECTED for s in wrong)
    return {"l3": {**sel, "tol_s": tol}, "true_verdict": v.status, "true_reason": v.reason,
            "wrong_candidates": len(wrong), "wrong_rejected": wrong_rej,
            "a8": {"service_ranking": rank, "hits": hits_at(rank, true),
                   "rank": rank.index(true) + 1 if true in rank else None},
            "a8b": {"service_ranking": rank_b, "hits": hits_at(rank_b, true),
                    "rank": rank_b.index(true) + 1 if true in rank_b else None}}


def window_stats(cache: dict, l3_cfg: dict, declared) -> dict:
    """What L0 and L3 say about one analysis window, independent of the case label: the
    number of anomalous entities and candidates, the L3 verdict on the A8 and A8b top-1
    (None when the list is empty) and the verdict counts over every anomalous candidate."""
    g = l3_cfg["g_variant"]
    tol = l3_tol(l3_cfg, cache)
    decl = declared if select_mode(cache)["mode"] != "trace" else None
    rank = [x["service"] for x in cache["prerank"]]
    rank_b = a8b_ranking(cache, tol, g, decl)
    verdict = lambda s: check_cached(s, cache, tol, g, decl).status  # noqa: E731
    cands = cache["anomalous_candidates"]
    return {"n_anomalous_entities": len(cache["anomalous_entities"]),
            "n_anomalous_candidates": len(cands), "n_candidates": len(cache["candidates"]),
            "a8_top1": rank[0] if rank else None,
            "a8_top1_verdict": verdict(rank[0]) if rank else None,
            "a8b_top1": rank_b[0] if rank_b else None,
            "a8b_top1_verdict": verdict(rank_b[0]) if rank_b else None,
            "a8b_len": len(rank_b),
            "anomalous_verdicts": dict(sorted(Counter(verdict(s) for s in cands).items()))}


def _dist(xs: list[int]) -> dict:
    return {"median": statistics.median(xs), "min": min(xs), "max": max(xs),
            "mean": sum(xs) / len(xs), "zero": sum(x == 0 for x in xs)} if xs else {}


def window_summary(ws: list[dict]) -> dict:
    """Aggregate of :func:`window_stats` over the cases of one system."""
    def count(key: str) -> dict:
        c = Counter(w[key] for w in ws)
        return {**{v: c.get(v, 0) for v in VERDICTS}, "empty": c.get(None, 0)}

    tot = Counter()
    for w in ws:
        tot.update(w["anomalous_verdicts"])
    return {"n_windows": len(ws),
            "anomalous_entities": _dist([w["n_anomalous_entities"] for w in ws]),
            "anomalous_candidates": _dist([w["n_anomalous_candidates"] for w in ws]),
            "candidates": _dist([w["n_candidates"] for w in ws]),
            "a8_top1_verdict": count("a8_top1_verdict"),
            "a8b_top1_verdict": count("a8b_top1_verdict"),
            "a8b_empty": sum(w["a8b_len"] == 0 for w in ws),
            "a8b_len": _dist([w["a8b_len"] for w in ws]),
            "windows_with_a_confirmed_candidate": sum(
                w["anomalous_verdicts"].get(CONFIRMED, 0) > 0 for w in ws),
            "anomalous_candidate_verdicts": {v: tot.get(v, 0) for v in VERDICTS}}


def _views(per: list[dict], arm: str) -> dict:
    """overall (errors dropped), overall_errors_as_miss, by_split and by_fault (as miss)."""
    ok = [p for p in per if "error" not in p]
    hit = lambda p: p[arm]["hits"] if "error" not in p else MISS  # noqa: E731
    out = {"overall": summarize([hit(p) for p in ok]) if ok else None,
           "overall_errors_as_miss": summarize([hit(p) for p in per])}
    for key in ("split", "fault"):
        out[f"by_{key}"] = {v: summarize([hit(p) for p in per if p[key] == v])
                            for v in sorted({p[key] for p in per})}
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--variant", default="main", choices=sorted(VARIANTS),
                    help="L0 cache variant; non-main outputs get the variant in the file name")
    ap.add_argument("--cache-root", type=Path, default=CACHE_ROOT)
    ap.add_argument("--manifest", type=Path, default=None,
                    help="cache manifest (RCE-004b); every file is checked against its sha256")
    ap.add_argument("--out-root", type=Path, default=OUT_ROOT)
    ap.add_argument("--systems", default="OB,SS,TT")
    ap.add_argument("--dataset", choices=["RE2", "RE3"], default="RE2")
    a = ap.parse_args(argv)
    t0 = time.time()
    l3_cfg = yaml.safe_load(ARMS_YAML.read_text(encoding="utf-8"))["l3"]
    expected = {}
    if a.manifest:
        m = json.loads(a.manifest.read_text(encoding="utf-8"))
        if m.get("variant", a.variant) != a.variant:
            raise SystemExit(f"manifest variant {m.get('variant')} != {a.variant}")
        expected = {c["case_id"]: c["sha256"] for c in m["cases"]}
    rows = [r for r in csv.DictReader(open(REPO / "experiments" / "v2" / "cases.csv", encoding="utf-8"))
            if r["dataset"] == a.dataset and r["system"] in a.systems.split(",")]
    for system in sorted({r["system"] for r in rows}):
        declared = declared_edges_for(system)
        per, params, modes = [], set(), Counter()
        for r in sorted((r for r in rows if r["system"] == system), key=lambda r: r["case_id"]):
            base = {"case_id": r["case_id"], "fault": r["fault"], "split": r["split"]}
            p = a.cache_root / a.variant / f"{r['case_id']}.json"
            try:
                sha = file_sha256(p)
                if expected and expected.get(r["case_id"]) != sha:
                    raise ValueError("cache sha256 does not match the manifest")
                cache = json.loads(p.read_text(encoding="utf-8"))
                params.add(cache["provenance"]["params_sha256"])
                res = run_case(r, cache, l3_cfg, declared)
                if a.variant != "main":
                    res["l0_window"] = window_stats(cache, l3_cfg, declared)
                modes[f"{res['l3']['mode']}/{res['l3']['topology']}"] += 1
                per.append({**base, "cache_sha256": sha, **res})
            except Exception as e:  # noqa: BLE001 - recorded, counted as a miss
                per.append({**base, "error": f"{type(e).__name__}: {e}"})
        ok = [p for p in per if "error" not in p]
        l3_summary = {
            "modes": dict(modes),
            "true_verdicts": dict(Counter(p["true_verdict"] for p in ok)),
            "wrong_rejected_rate": (sum(p["wrong_rejected"] for p in ok)
                                    / max(1, sum(p["wrong_candidates"] for p in ok))),
            "mean_a8b_len": sum(len(p["a8b"]["service_ranking"]) for p in ok) / max(1, len(ok)),
            "mean_a8_len": sum(len(p["a8"]["service_ranking"]) for p in ok) / max(1, len(ok)),
        }
        prov = {"dataset": dataset_dir(a.dataset, system), "variant": a.variant, "commit": _git_head(),
                "run_date_utc": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                "script": "agent_v2/baselines/a8_all.py", "cache_root": _portable(a.cache_root),
                "manifest": _portable(a.manifest),
                "manifest_sha256": file_sha256(a.manifest) if a.manifest else None,
                "manifest_checked": bool(expected), "params_sha256": sorted(params),
                "l3_config": l3_cfg, "declared_topology_edges": None if declared is None else len(declared),
                "scorer": "agent_v2/scoring/rcaeval_metrics.py", "llm": None, "tokens": 0,
                "cost_usd": 0.0}
        if a.variant != "main":
            prov["window"] = VARIANTS[a.variant]
            if VARIANTS[a.variant]["anchor"] < 0:
                prov["note"] = ("healthy control: no fault in the analysis window; hits are "
                                "scored against the label of the injection that follows it")
            l3_summary = {**l3_summary, "l0_window": window_summary(
                [p["l0_window"] for p in per if "error" not in p])}
        errors = [{"case_id": p["case_id"], "error": p["error"]} for p in per if "error" in p]
        for arm in ("a8", "a8b"):
            doc = {"provenance": {**prov, "method": arm,
                                  "definition": ("L0 pre-ranking" if arm == "a8" else
                                                 "L0 pre-ranking minus the services L3 rejects")},
                   **_views(per, arm), "l3": l3_summary,
                   # same layout as the other baselines: error case ids, per-case hits on top
                   "errors": [e["case_id"] for e in errors], "error_details": errors,
                   "per_case": [{**{k: v for k, v in p.items() if k not in ("a8", "a8b")},
                                 **p[arm]} for p in per if "error" not in p]}
            out = a.out_root / dataset_dir(a.dataset, system) / arm_file(arm, a.variant)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(doc, indent=1) + "\n", encoding="utf-8", newline="\n")
        f = lambda s: "/".join(f"{s[k]:.3f}" for k in ("AC@1", "AC@3", "Avg@5"))  # noqa: E731
        for arm in ("a8", "a8b"):
            v = _views(per, arm)
            print(f"{system} {arm:4} all {f(v['overall_errors_as_miss'])}  "
                  + "  ".join(f"{s} {f(x)}" for s, x in v["by_split"].items()))
        print(f"{system} L3 {l3_summary} errors {len(errors)}")
    if a.variant == "main":
        summary = compare(a.out_root, rows, a.dataset)
    else:
        summary = variant_summary(a.out_root, rows, a.dataset, a.variant)
    (a.out_root / summary_name(a.dataset, a.variant)).write_text(
        json.dumps(summary, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"wall {time.time() - t0:.1f}s")
    return 0


REFERENCES = ("b0_chance", "baro", "a8", "a8b")


def compare(out_root: Path, rows: list[dict], dataset: str = "RE2",
            files: dict[str, str] | None = None) -> dict:
    """AC@1/AC@3/Avg@5 by system and split (test, dev, all) for A8, A8b and the B0 and
    BARO files already in ``out_root``, errors and cases missing from a file as misses.
    B0 per case holds expected hits; the other methods 0/1 hits (``hits`` or a ranking).
    ``files`` maps a method name to its file name in each dataset folder (default: the
    ``REFERENCES`` of the ``main`` variant)."""
    files = files or {m: f"{m}.json" for m in REFERENCES}
    split = {r["case_id"]: r["split"] for r in rows}
    true = {r["case_id"]: r["service"] for r in rows}
    out = {}
    for system in sorted({r["system"] for r in rows}):
        ids = sorted(r["case_id"] for r in rows if r["system"] == system)
        out[system] = {}
        for m, fname in files.items():
            p = out_root / dataset_dir(dataset, system) / fname
            if not p.exists():
                continue
            hits = {}
            for c in json.loads(p.read_text(encoding="utf-8"))["per_case"]:
                if "error" in c:
                    continue
                if "hits" in c:
                    hits[c["case_id"]] = c["hits"]
                else:
                    hits[c["case_id"]] = hits_at(c["service_ranking"], true[c["case_id"]])
            cell = {}
            for s in ("test", "dev", "all"):
                sel = [i for i in ids if s == "all" or split[i] == s]
                if sel:
                    cell[s] = summarize([hits.get(i, MISS) for i in sel])
            out[system][m] = cell
    return out


def variant_summary(out_root: Path, rows: list[dict], dataset: str, variant: str) -> dict:
    """Summary of a non-main variant: AC@k of its A8/A8b and of the ``main`` A8/A8b files
    on the same cases (missing files are skipped), and the per-system ``l0_window`` block."""
    files = {"a8": arm_file("a8", variant), "a8b": arm_file("a8b", variant),
             "a8_main": "a8.json", "a8b_main": "a8b.json"}
    window = {}
    for system in sorted({r["system"] for r in rows}):
        p = out_root / dataset_dir(dataset, system) / arm_file("a8", variant)
        if p.exists():
            window[system] = json.loads(p.read_text(encoding="utf-8"))["l3"].get("l0_window")
    out = {"variant": variant, "window": VARIANTS[variant],
           "accuracy": compare(out_root, rows, dataset, files), "l0_window": window}
    if VARIANTS[variant]["anchor"] < 0:
        out["note"] = ("healthy control: no fault in the analysis window; accuracy is scored "
                       "against the label of the injection that follows it")
    return out


if __name__ == "__main__":
    raise SystemExit(main())
