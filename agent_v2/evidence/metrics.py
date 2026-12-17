"""Metric anomalies: robust z of the anomalous window against the normal one (contract §5)."""
from __future__ import annotations

import numpy as np
import pandas as pd

from agent_v2.evidence.entities import kind
from agent_v2.evidence.params import PARAMS


def first_run(times: np.ndarray, flags: np.ndarray, length: int, step: int) -> int | None:
    """Start time of the first run of ``length`` consecutive flagged samples.

    Samples are consecutive when their times differ by ``step``; a gap breaks the run.
    """
    run, start, prev = 0, None, None
    for t, f in zip(times, flags):
        if f and prev is not None and run > 0 and t - prev == step:
            run += 1
        elif f:
            run, start = 1, t
        else:
            run = 0
        prev = t
        if run >= length:
            return int(start)
    return None


def robust_z(normal: np.ndarray, anomalous: np.ndarray, p: dict) -> tuple[np.ndarray, float, float]:
    med = float(np.median(normal))
    mad = float(np.median(np.abs(normal - med)))
    s = max(p["mad_scale"] * mad, p["rel_floor"] * abs(med), p["abs_floor"])
    z = np.clip((anomalous - med) / s, -p["z_cap"], p["z_cap"])
    return z, med, s


def analyse(df: pd.DataFrame, system: str, t0: float, w_n: int, w_a: int) -> dict[str, dict]:
    """Per entity: kind, its top series, onset and the magnitude used by the pre-ranking.

    ``df`` is ``metrics.csv`` as read; ``t0`` the analysis time 0 (unix seconds).
    """
    p = PARAMS["metrics"]
    prefixes = tuple(PARAMS["prerank"]["metric_prefixes"])
    df = df[df["time"].notna()]
    rel = np.round(df["time"].to_numpy(dtype=float) - t0).astype(np.int64)
    in_n = (rel >= -w_n) & (rel < 0)
    in_a = (rel >= 0) & (rel < w_a)
    t_a = rel[in_a]
    out: dict[str, dict] = {}
    for col in sorted(c for c in df.columns if c != "time"):
        entity, _, metric = col.partition("_")
        k = kind(system, entity)
        if k is None or not metric:
            continue
        values = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
        vn, va = values[in_n], values[in_a]
        keep = ~np.isnan(va)
        vn, va, ta = vn[~np.isnan(vn)], va[keep], t_a[keep]
        if len(vn) == 0 or len(va) == 0:
            continue
        z, med, s = robust_z(vn, va, p)
        absz = np.abs(z)
        i = int(np.argmax(absz))
        appeared = bool(np.all(np.abs(vn) <= p["abs_floor"]) and np.any(np.abs(va) > p["abs_floor"]))
        series = {
            "metric": metric,
            "max_abs_z": float(absz[i]),
            "direction": "up" if z[i] >= 0 else "down",
            "t_max": int(ta[i]),
            "first_crossing": first_run(ta, absz >= p["z_threshold"], p["persistence_s"], 1),
            "median_normal": med,
            "median_anomalous": float(np.median(va)),
            "appeared": appeared,
        }
        e = out.setdefault(entity, {"kind": k, "series": [], "onset": None, "prerank_mag": 0.0})
        e["series"].append(series)
        if series["first_crossing"] is not None:
            e["onset"] = series["first_crossing"] if e["onset"] is None else min(e["onset"], series["first_crossing"])
            if metric.startswith(prefixes):
                e["prerank_mag"] = max(e["prerank_mag"], series["max_abs_z"])
    for e in out.values():
        e["n_series"] = len(e["series"])
        e["n_crossing"] = sum(s["first_crossing"] is not None for s in e["series"])
        e["series"] = sorted(e["series"], key=lambda s: (-s["max_abs_z"], s["metric"]))[:p["max_series_per_entity"]]
    return out
