"""Frozen L0 parameters (specs/007-redesign-v2/contracts/l0_and_interface.md).

Everything that changes the content of an L0 cache lives here, so the cache can record a
single hash of it. Thresholds marked "dev" may be tuned on the development split only
(RE2-OB rep 1) and are then frozen; a change after the freeze is a logged deviation.
"""
from __future__ import annotations

import hashlib
import json

# Window variants (seconds). ``anchor`` is the offset of the analysis time 0 from the
# injection time: 0 for real cases, -360 for the healthy-control pseudo-injection.
VARIANTS: dict[str, dict] = {
    "main": {"anchor": 0, "w_n": 600, "w_a": 600},        # primary analysis
    "case360": {"anchor": 0, "w_n": 360, "w_a": 360},     # same length as the controls
    "control360": {"anchor": -360, "w_n": 360, "w_a": 360},  # healthy control
}

PARAMS: dict = {
    "version": 2,
    "metrics": {
        "mad_scale": 1.4826,
        "rel_floor": 0.01,          # s >= rel_floor * |median_n|
        "abs_floor": 1e-6,
        "z_cap": 100.0,
        "z_threshold": 5.0,         # dev, tuned 2026-12-09 (experiments/v2/l0_dev/tuning.md)
        "persistence_s": 60,        # dev: consecutive seconds above threshold
        "max_series_per_entity": 5,
    },
    "logs": {
        "bin_s": 15,
        "drain_sim_th": 0.4,
        "drain_depth": 4,
        "drain_max_children": 100,
        # Order matters: longer, more specific patterns first.
        "masks": [
            [r"[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}", "UUID"],
            [r"\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}(?::\d+)?", "IP"],
            [r"\b0x[0-9a-fA-F]+\b|\b[0-9a-fA-F]{16,}\b", "HEX"],
            [r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}:\d{2}(?:[.,]\d+)?(?:Z|[+-]\d{2}:?\d{2})?", "TS"],
            [r"[-+]?\d+(?:\.\d+)?", "NUM"],
        ],
        "error_pattern": r"(?i)error|exception|fail|timeout",
        "z_threshold": 3.0,         # dev, on 15 s bin counts
        "persistence_bins": 2,      # dev
        "min_new_count": 3,         # a new template counts as anomalous from this many lines
        "max_templates_per_entity": 5,
    },
    "traces": {
        "bin_s": 15,
        "min_calls_disappeared": 10,
        "z_threshold": 3.0,         # dev, on per-bin p99 latency
        "persistence_bins": 2,      # dev
        "min_calls_per_bin": 5,
        "max_edges_per_entity": 5,
    },
    "prerank": {
        # Only signals present in both OB and TT (contract section 8).
        "metric_prefixes": ["container-cpu", "container-memory", "istio-latency"],
        "modalities": ["metrics", "logs", "traces"],
        "weights": "equal",
    },
}


def params_sha256() -> str:
    blob = json.dumps({"params": PARAMS, "variants": VARIANTS}, sort_keys=True)
    return hashlib.sha256(blob.encode()).hexdigest()
