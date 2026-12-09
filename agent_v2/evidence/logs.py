"""Log evidence: drain3 templates, counts per 15 s bin, normal against anomalous (contract §6).

Determinism: lines are sorted by ``(timestamp_ns, container, message)`` before mining, one
miner per entity, and a template is identified by the hash of its final text, not by the
order in which drain3 created it. The OB-only columns (``level``, ``req_path``, ``error``)
and the precomputed ``cluster_id``/``log_template`` are never read.
"""
from __future__ import annotations

import hashlib
import re

import numpy as np
import pandas as pd
from drain3 import TemplateMiner
from drain3.masking import MaskingInstruction
from drain3.template_miner_config import TemplateMinerConfig

from agent_v2.evidence.entities import kind
from agent_v2.evidence.metrics import first_run, robust_z
from agent_v2.evidence.params import PARAMS

LOG_COLUMNS = ["timestamp", "container_name", "message"]
_COUNT_Z = {"mad_scale": 1.4826, "rel_floor": 0.0, "abs_floor": 1.0, "z_cap": 100.0}


def template_id(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:8]


def _miner() -> TemplateMiner:
    p = PARAMS["logs"]
    cfg = TemplateMinerConfig()
    cfg.drain_sim_th = p["drain_sim_th"]
    cfg.drain_depth = p["drain_depth"]
    cfg.drain_max_children = p["drain_max_children"]
    cfg.masking_instructions = [MaskingInstruction(rx, name) for rx, name in p["masks"]]
    cfg.profiling_enabled = False
    return TemplateMiner(config=cfg)


def read_logs(path) -> pd.DataFrame:
    df = pd.read_csv(path, usecols=LOG_COLUMNS, dtype={"container_name": str, "message": str},
                     keep_default_na=False)
    df["timestamp"] = pd.to_numeric(df["timestamp"], errors="coerce")
    return df[df["timestamp"].notna()]


def _mine(miner: TemplateMiner, messages: list[str]) -> list[int]:
    return [miner.add_log_message(m)["cluster_id"] for m in messages]


def analyse(df: pd.DataFrame, system: str, t0: float, w_n: int, w_a: int) -> dict[str, dict]:
    p = PARAMS["logs"]
    b = p["bin_s"]
    err = re.compile(p["error_pattern"])
    rel = df["timestamp"].to_numpy(dtype=float) / 1e9 - t0
    df = df.assign(rel=rel)
    df = df[(df["rel"] >= -w_n) & (df["rel"] < w_a)]
    df = df.sort_values(["timestamp", "container_name", "message"], kind="mergesort")
    n_bins_n, n_bins_a = w_n // b, w_a // b
    out: dict[str, dict] = {}
    for entity, g in df.groupby("container_name", sort=True):
        k = kind(system, entity)
        if k is None:
            continue
        bins = np.floor(g["rel"].to_numpy() / b).astype(np.int64)
        msgs = g["message"].tolist()
        normal = bins < 0
        known = _miner()
        ids_n = _mine(known, [m for m, f in zip(msgs, normal) if f])
        clusters = {c.cluster_id: c.get_template() for c in known.drain.clusters}
        new = _miner()
        ids_a: list[tuple[str, bool]] = []
        pending: list[tuple[int, str]] = []
        for j, (m, f) in enumerate(zip(msgs, normal)):
            if f:
                continue
            c = known.match(m, full_search_strategy="fallback")
            if c is not None:
                ids_a.append((clusters[c.cluster_id], False))
            else:
                pending.append((len(ids_a), m))
                ids_a.append(("", True))
        new_ids = _mine(new, [m for _, m in pending])
        new_templates = {c.cluster_id: c.get_template() for c in new.drain.clusters}
        for (pos, _), cid in zip(pending, new_ids):
            ids_a[pos] = (new_templates[cid], True)
        # counts[template] = (normal bin counts, anomalous bin counts)
        counts: dict[str, list] = {}
        is_new: dict[str, bool] = {}
        for cid, bn in zip(ids_n, bins[normal]):
            t = clusters[cid]
            counts.setdefault(t, [np.zeros(n_bins_n), np.zeros(n_bins_a)])[0][bn + n_bins_n] += 1
            is_new[t] = False
        for (t, nw), bn in zip(ids_a, bins[~normal]):
            counts.setdefault(t, [np.zeros(n_bins_n), np.zeros(n_bins_a)])[1][bn] += 1
            is_new.setdefault(t, nw)
        merged: dict[str, dict] = {}
        for t in sorted(counts):
            cn, ca = counts[t]
            tid = template_id(t)
            m = merged.setdefault(tid, {"text": t, "cn": np.zeros(n_bins_n), "ca": np.zeros(n_bins_a),
                                        "new": True})
            m["cn"] += cn
            m["ca"] += ca
            m["new"] = m["new"] and is_new[t]
        templates = []
        for tid, m in merged.items():
            z, _, _ = robust_z(m["cn"], m["ca"], _COUNT_Z)
            absz = np.abs(z)
            i = int(np.argmax(absz))
            fc = first_run(np.arange(n_bins_a), absz >= p["z_threshold"], p["persistence_bins"], 1)
            if m["new"] and m["ca"].sum() < p["min_new_count"]:
                fc = None
            templates.append({
                "id": tid, "template": m["text"][:300], "new": m["new"],
                "error_keyword": bool(err.search(m["text"])),
                "count_normal": int(m["cn"].sum()), "count_anomalous": int(m["ca"].sum()),
                "max_abs_z": float(absz[i]), "t_max": int(i * b),
                "first_crossing": None if fc is None else int(fc * b),
            })
        crossing = [t for t in templates if t["first_crossing"] is not None]
        out[entity] = {
            "kind": k,
            "n_templates": len(templates),
            "n_new": sum(t["new"] for t in templates),
            "n_crossing": len(crossing),
            "onset": min((t["first_crossing"] for t in crossing), default=None),
            "prerank_mag": max((t["max_abs_z"] for t in crossing), default=0.0),
            "templates": sorted(templates, key=lambda t: (-t["max_abs_z"], t["id"]))[:p["max_templates_per_entity"]],
        }
    return out
