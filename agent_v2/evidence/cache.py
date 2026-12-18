"""L0 evidence cache: one canonical JSON per case and window variant (contract §8-9).

Usage:
  uv run python -m agent_v2.evidence.cache --data-root data/rcaeval/full \
      --dataset RE2 --system OB --split dev --variant main
  (resumable: a case whose cache exists with the same parameter hash is skipped)

The module receives file paths, the injection time and the system; the case key and
directory never reach the output, which passes ``assert_no_leak`` before it is written.
It opens only ``INPUT_FILES``; answer-bearing files (``root_cause.txt``, RE3-SS) are never
read. A modality file with a header and no rows counts as absent (RE3-SS traces).
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import importlib.metadata as md
import json
import math
import platform
import sys
import time
from pathlib import Path

from agent_v2.data.rcaeval import Case, discover_cases, read_inject_time
from agent_v2.data.registry import opaque_id, split_of
from agent_v2.evidence import logs as L
from agent_v2.evidence import metrics as M
from agent_v2.evidence import traces as T
from agent_v2.evidence.entities import CANDIDATES, SLI
from agent_v2.evidence.params import PARAMS, VARIANTS, params_sha256
from agent_v2.perturbation.leak_test import (FORBIDDEN_CASE_FILES, assert_no_leak,
                                             assert_not_forbidden_input)

REPO = Path(__file__).resolve().parents[2]
CACHE_ROOT = REPO / "experiments" / "v2" / "cache_l0"
MODALITIES = ("metrics", "logs", "traces")
# The only files of a case folder the builder opens (allow-list; leak test, forbidden inputs).
INPUT_FILES = ("inject_time.txt", *(f"{m}.csv" for m in MODALITIES))
assert not set(INPUT_FILES) & FORBIDDEN_CASE_FILES


def file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canonical(obj):
    """Round floats to 6 decimals and turn NaN/inf into None, recursively."""
    if isinstance(obj, float):
        return None if not math.isfinite(obj) else round(obj, 6)
    if isinstance(obj, dict):
        return {str(k): canonical(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [canonical(v) for v in obj]
    return obj


def dumps(obj) -> str:
    return json.dumps(canonical(obj), sort_keys=True, ensure_ascii=False, indent=1) + "\n"


def rank_normalise(values: dict[str, float]) -> dict[str, float]:
    """Rank of each positive value scaled to (0, 1]; zero stays zero; ties share the mean rank."""
    pos = sorted((v, k) for k, v in values.items() if v > 0)
    out = {k: 0.0 for k in values}
    if not pos:
        return out
    i = 0
    while i < len(pos):
        j = i
        while j + 1 < len(pos) and pos[j + 1][0] == pos[i][0]:
            j += 1
        r = (i + j) / 2 + 1
        for _, k in pos[i:j + 1]:
            out[k] = r / len(pos)
        i = j + 1
    return out


def prerank(system: str, per_modality: dict[str, dict], onsets: dict[str, int | None]) -> list[dict]:
    """Evidence-only ranking of the candidate services (arm A8), fixed a priori."""
    cands = sorted(CANDIDATES[system])
    norm = {m: rank_normalise({c: per_modality[m].get(c, {}).get("prerank_mag", 0.0) for c in cands})
            for m in MODALITIES}
    rows = []
    for c in cands:
        score = max(norm[m][c] for m in MODALITIES)
        on = onsets.get(c)
        rows.append({"service": c, "score": score, "by_modality": {m: norm[m][c] for m in MODALITIES},
                     "onset": on})
    rows.sort(key=lambda r: (-r["score"], r["onset"] if r["onset"] is not None else math.inf, r["service"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def evidence_items(metrics: dict, logs: dict, traces: dict, onsets: dict) -> list[dict]:
    items = []
    for ent in sorted(metrics):
        for s in metrics[ent]["series"]:
            if s["first_crossing"] is None:
                continue
            items.append({"id": f"m:{ent}:{s['metric']}@{s['first_crossing']}", "entity": ent,
                          "modality": "metrics", "max_abs_z": s["max_abs_z"], "direction": s["direction"],
                          "appeared": s["appeared"]})
    for ent in sorted(logs):
        for t in logs[ent]["templates"]:
            if t["first_crossing"] is None:
                continue
            items.append({"id": f"log:{ent}:{t['id']}", "entity": ent, "modality": "logs",
                          "max_abs_z": t["max_abs_z"], "new": t["new"], "template": t["template"],
                          "count_normal": t["count_normal"], "count_anomalous": t["count_anomalous"]})
    seen = set()
    for ent in sorted(traces):
        for e in traces[ent]["edges"]:
            for stat in ("disappeared", "p99"):
                key = (e["src"], e["dst"], stat)
                if key in seen:
                    continue
                if stat == "disappeared" and not e["disappeared"]:
                    continue
                if stat == "p99" and not (e["p99_ratio"] and abs(math.log(e["p99_ratio"])) >= math.log(2)):
                    continue
                seen.add(key)
                items.append({"id": f"tr:{e['src']}->{e['dst']}:{stat}", "entity": e["dst"],
                              "modality": "traces", "p99_ratio": e["p99_ratio"],
                              "count_normal": e["count_normal"], "count_anomalous": e["count_anomalous"]})
    for ent in sorted(onsets):
        if onsets[ent] is not None:
            items.append({"id": f"on:{ent}", "entity": ent, "modality": "onset", "t": onsets[ent]})
    return items


def has_rows(path: Path) -> bool:
    """True when ``path`` exists and has at least one line after the header.

    RE3-SS ships 13 ``traces.csv`` with the header and no span; such a file counts as
    absent, so the cache equals the one of a case without the file (RE2-SS, other RE3-SS).
    """
    if not path.is_file():
        return False
    with open(path, "rb") as fh:
        fh.readline()
        return any(line.strip() for line in fh)


def build(case: Case, variant: str = "main") -> dict:
    v = VARIANTS[variant]
    for name in INPUT_FILES:
        assert_not_forbidden_input(case.path / name)
    t0 = read_inject_time(case.path) + v["anchor"]
    w_n, w_a = v["w_n"], v["w_a"]
    files = {m: case.path / f"{m}.csv" for m in MODALITIES}
    present = {m: has_rows(f) for m, f in files.items()}
    per: dict[str, dict] = {m: {} for m in MODALITIES}
    g_obs, availability = {"strict": [], "extended": []}, {"error_rate": False, "latency": False,
                                                            "topology": False}
    import pandas as pd
    per["metrics"] = M.analyse(pd.read_csv(files["metrics"]), case.system, t0, w_n, w_a)
    if present["logs"]:
        per["logs"] = L.analyse(L.read_logs(files["logs"]), case.system, t0, w_n, w_a)
    if present["traces"]:
        per["traces"], g_obs, availability = T.analyse(T.read_traces(files["traces"]), case.system, t0, w_n, w_a)
    entities = sorted(set().union(*[set(per[m]) for m in MODALITIES]))
    onsets = {}
    for e in entities:
        ts = [per[m][e]["onset"] for m in MODALITIES if e in per[m] and per[m][e]["onset"] is not None]
        onsets[e] = min(ts) if ts else None
    anomalous = sorted(e for e in entities if onsets[e] is not None)
    out = {
        "case_id": opaque_id(case),
        "system": case.system,
        "variant": variant,
        "window": {"w_n": w_n, "w_a": w_a, "anchor": v["anchor"], "time_unit": "s relative to time 0"},
        "candidates": sorted(CANDIDATES[case.system]),
        "sli": SLI[case.system],
        "availability": {"logs": present["logs"], "traces": present["traces"],
                         "trace_error_rate": availability["error_rate"]},
        "entities": {e: {"kind": next(per[m][e]["kind"] for m in MODALITIES if e in per[m]),
                         "onset": onsets[e]} for e in entities},
        "anomalous_entities": anomalous,
        "anomalous_candidates": [e for e in anomalous if e in CANDIDATES[case.system]],
        "metrics": per["metrics"], "logs": per["logs"], "traces": per["traces"],
        "g_obs": g_obs,
        "prerank": prerank(case.system, per, onsets),
        "evidence": evidence_items(per["metrics"], per["logs"], per["traces"], onsets),
        "provenance": {
            "params": PARAMS, "params_sha256": params_sha256(),
            "inputs_sha256": {m: file_sha256(f) for m, f in files.items() if present[m]},
            "versions": {"python": platform.python_version(),
                         **{p: md.version(p) for p in ("numpy", "pandas", "drain3")}},
        },
    }
    assert_no_leak(out, case)
    return out


def cache_path(case: Case, variant: str, root: Path = CACHE_ROOT) -> Path:
    return root / variant / f"{opaque_id(case)}.json"


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Build the L0 evidence cache")
    ap.add_argument("--data-root", type=Path, required=True)
    ap.add_argument("--dataset", default="RE2")
    ap.add_argument("--system", choices=["OB", "SS", "TT"], default=None)
    ap.add_argument("--split", choices=["dev", "test"], default=None)
    ap.add_argument("--variant", choices=sorted(VARIANTS), default="main")
    ap.add_argument("--out-root", type=Path, default=CACHE_ROOT)
    ap.add_argument("--limit", type=int, default=None)
    a = ap.parse_args(argv)
    cases = [c for c in discover_cases(a.data_root) if c.dataset == a.dataset
             and (a.system is None or c.system == a.system) and (a.split is None or split_of(c) == a.split)]
    cases = cases[:a.limit] if a.limit else cases
    sha = params_sha256()
    log_rows = []
    for i, c in enumerate(cases, 1):
        p = cache_path(c, a.variant, a.out_root)
        if p.exists() and json.loads(p.read_text(encoding="utf-8"))["provenance"]["params_sha256"] == sha:
            continue
        t = time.time()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(dumps(build(c, a.variant)), encoding="utf-8", newline="\n")
        dt = time.time() - t
        log_rows.append((opaque_id(c), round(dt, 1)))
        print(f"[l0] {i}/{len(cases)} {opaque_id(c)} {dt:.1f}s", file=sys.stderr, flush=True)
    print(f"[l0] done: {len(log_rows)} built, {len(cases) - len(log_rows)} up to date", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
