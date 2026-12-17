"""Trace evidence and the observed topology ``G_obs`` (contract §7).

Edges come from parent/child spans of different services (``strict``). The ``extended``
variant adds client spans whose callee is readable from the operation name
(OB ``hipstershop.<Svc>/<Method>``); which variant L3 uses is decided on dev. Durations
are microseconds. The error rate exists only where ``statusCode`` is filled (RE2-OB).
"""
from __future__ import annotations

import re

import numpy as np
import pandas as pd

from agent_v2.evidence.entities import CANDIDATES, canonical_trace_service, kind
from agent_v2.evidence.metrics import first_run, robust_z
from agent_v2.evidence.params import PARAMS

TRACE_COLUMNS = ["spanID", "parentSpanID", "serviceName", "operationName", "startTime",
                 "duration", "statusCode"]
_LAT_Z = {"mad_scale": 1.4826, "rel_floor": 0.01, "abs_floor": 1.0, "z_cap": 100.0}
_CLIENT_OP = re.compile(r"^hipstershop\.(\w+)/")
_OK_STATUS = {"", "0", "0.0"}


def read_traces(path) -> pd.DataFrame:
    return pd.read_csv(path, usecols=TRACE_COLUMNS, keep_default_na=False,
                       dtype={"spanID": str, "parentSpanID": str, "serviceName": "category",
                              "operationName": str, "statusCode": str})


def _q(x: np.ndarray, q: float) -> float | None:
    return float(np.percentile(x, q)) if len(x) else None


def analyse(df: pd.DataFrame, system: str, t0: float, w_n: int, w_a: int) -> tuple[dict, dict, dict]:
    """Return ``(per_entity, g_obs, availability)``."""
    p = PARAMS["traces"]
    b = p["bin_s"]
    start = pd.to_numeric(df["startTime"], errors="coerce").to_numpy(dtype=float)
    rel = start / 1e6 - t0
    keep = (rel >= -w_n) & (rel < w_a)
    d = df.loc[keep, ["spanID", "parentSpanID", "serviceName", "operationName", "duration", "statusCode"]].copy()
    d["rel"] = rel[keep]
    d["svc"] = [canonical_trace_service(system, str(s)) for s in d["serviceName"]]
    d = d[[kind(system, s) is not None for s in d["svc"]]]
    d["duration"] = pd.to_numeric(d["duration"], errors="coerce")
    d["normal"] = d["rel"] < 0
    parent_svc = d.drop_duplicates("spanID").set_index("spanID")["svc"]
    d["psvc"] = d["parentSpanID"].map(parent_svc)
    cross = d[d["psvc"].notna() & (d["psvc"] != d["svc"])]
    # Server-side (entry) spans of a service: root spans or spans whose parent is another service.
    entry = d[d["psvc"].isna() | (d["psvc"] != d["svc"])]

    has_status = bool((~d["statusCode"].isin(_OK_STATUS)).any() or (d["statusCode"] != "").any())
    availability = {"error_rate": has_status, "latency": True, "topology": True}

    # --- G_obs (normal window)
    cn = cross[cross["normal"]]
    strict = sorted({(a, c) for a, c in zip(cn["psvc"], cn["svc"])})
    extended = set(strict)
    if system == "OB":
        candidates = CANDIDATES[system]
        dn = d[d["normal"]]
        for svc, op in zip(dn["svc"], dn["operationName"]):
            m = _CLIENT_OP.match(op)
            if m:
                callee = m.group(1).lower()
                if callee in candidates and callee != svc:
                    extended.add((svc, callee))
    g_obs = {"strict": [list(e) for e in strict], "extended": [list(e) for e in sorted(extended)]}

    # --- edges, normal vs anomalous
    edges = []
    for (a, c), g in cross.groupby(["psvc", "svc"], sort=True):
        dn_ = g.loc[g["normal"], "duration"].dropna().to_numpy()
        da_ = g.loc[~g["normal"], "duration"].dropna().to_numpy()
        p99n, p99a = _q(dn_, 99), _q(da_, 99)
        ratio = (p99a / p99n) if (p99n and p99a is not None) else None
        edges.append({
            "src": a, "dst": c, "count_normal": int(len(dn_)), "count_anomalous": int(len(da_)),
            "p50_normal": _q(dn_, 50), "p50_anomalous": _q(da_, 50),
            "p99_normal": p99n, "p99_anomalous": p99a,
            "p99_ratio": ratio,
            "disappeared": bool(len(dn_) >= p["min_calls_disappeared"] and len(da_) == 0),
        })

    # --- per service latency of entry spans, per bin
    n_bins_n, n_bins_a = w_n // b, w_a // b
    out: dict[str, dict] = {}
    for svc, g in entry.groupby("svc", sort=True):
        bins = np.floor(g["rel"].to_numpy() / b).astype(np.int64)
        dur = g["duration"].to_numpy(dtype=float)
        p99 = np.full(n_bins_n + n_bins_a, np.nan)
        for i in range(-n_bins_n, n_bins_a):
            x = dur[(bins == i) & ~np.isnan(dur)]
            if len(x) >= p["min_calls_per_bin"]:
                p99[i + n_bins_n] = np.percentile(x, 99)
        pn, pa = p99[:n_bins_n], p99[n_bins_n:]
        e = {"kind": kind(system, svc), "onset": None, "prerank_mag": 0.0,
             "calls_normal": int((bins < 0).sum()), "calls_anomalous": int((bins >= 0).sum()),
             "latency_max_abs_z": None, "error_rate_normal": None, "error_rate_anomalous": None}
        okn, oka = ~np.isnan(pn), ~np.isnan(pa)
        if okn.sum() and oka.sum():
            z, _, _ = robust_z(pn[okn], pa[oka], _LAT_Z)
            absz = np.abs(z)
            ta = np.arange(n_bins_a)[oka]
            fc = first_run(ta, absz >= p["z_threshold"], p["persistence_bins"], 1)
            e["latency_max_abs_z"] = float(absz.max())
            if fc is not None:
                e["onset"] = int(fc * b)
                e["prerank_mag"] = float(absz.max())
        if availability["error_rate"]:
            st = g["statusCode"].to_numpy()
            errs = ~np.isin(st, list(_OK_STATUS))
            nn, na = bins < 0, bins >= 0
            e["error_rate_normal"] = float(errs[nn].mean()) if nn.any() else None
            e["error_rate_anomalous"] = float(errs[na].mean()) if na.any() else None
        out[svc] = e

    def edge_key(x):
        r = x["p99_ratio"]
        return (not x["disappeared"], -(abs(np.log(r)) if r else 0.0), x["src"], x["dst"])
    for svc, e in out.items():
        mine = [x for x in edges if x["dst"] == svc or x["src"] == svc]
        e["edges"] = sorted(mine, key=edge_key)[:p["max_edges_per_entity"]]
    return out, g_obs, availability
