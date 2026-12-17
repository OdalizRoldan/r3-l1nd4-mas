"""Simple-harness LLM agent, baseline B2 (spec 007 FR14, RDS-061; spec 008 B2).

A deliberately simple, "free to look" agent: one ReAct loop, generic data-access tools,
a minimal prompt, and nothing of the proposed architecture (no knowledge source, no L3, no
mixture of experts). It answers whether a capable model with plain access to the data needs
the structure at all.

What is shared with the other LLM arms, so the comparison is fair (spec 007 CA15):

- the case input (``agent_v2.agents.prompts.case_message``, the reduced input of option C,
  2026-12-16: candidates, entry service, entities with kind, windows, availability; no
  evidence and no pre-ranking);
- the loop, budgets and their accounting, the tool-free last call and the strict JSON
  finalize: ``SimpleHarness`` reuses the graph of ``agent_v2.agents.single.SingleAgent``
  with ``with_l3=False`` (first valid answer accepted, ``validation: not_run``; never
  repaired);
- the answer section of the system prompt (identical text) and the leak gate: every text
  that reaches the model passes ``guard`` (raw log lines included).

What differs: the prompt has no knowledge or validation paragraph, and the tools are the
generic ones of plan §9 instead of the knowledge and evidence tools:

- ``list_services``: candidates, other entities with their kind, entry service;
- ``get_l0_summary``: without an entity, the case-level L0 summary (anomalous entities with
  onsets and every evidence item: ``agent_v2.agents.prompts.evidence_summary``, the same data
  as the single agent's ``get_evidence_summary``); with an entity, everything L0 computed
  for it (metric series, log templates, trace edges, onset);
- ``query_metrics`` / ``query_logs`` / ``query_traces``: the case's raw RCAEval tables,
  restricted to the analysis window (normal ``[-w_n, 0)``, anomalous ``[0, w_a)``, seconds
  relative to time 0), summarised so that one call fits the context. Absolute timestamps
  never reach the model.

The raw tables are the only extra input. ``raw_tables: false`` in the arm drops the three
``query_*`` tools (L0-only variant); B2 as frozen in ``config/v2/arms.yaml`` keeps them,
which is the reading of FR14 ("generic data-access tools over the case's L0 evidence and
raw tables").
"""
from __future__ import annotations

import math
import time
from pathlib import Path
from typing import Any, Callable

from agent_v2.agents import prompts as P
from agent_v2.agents.evidence_tools import EvidenceTools
from agent_v2.agents.single import Budgets, SingleAgent, _openai_tool

# Output caps per call (rows), so one result cannot flood the context.
MAX_METRIC_COLUMNS = 20
METRIC_BIN_S = 60
MAX_LOG_LINES = 50
DEFAULT_LOG_LINES = 20
MAX_LOG_CHARS = 300
MAX_TRACE_GROUPS = 30

HARNESS_INTRO = """You are a site reliability engineer doing root-cause analysis of one incident in a microservice system.

A fault was injected into exactly one application service at time 0. Your task is to rank the candidate services by how likely each is to be the root cause.

The case input lists the services and which kinds of evidence are available; it does not contain the evidence. The tools give you the list of services, a summary of the evidence computed for the window around time 0 (for the whole case or per entity), and the raw metrics, logs and traces of the same window (times in seconds relative to time 0). Look at whatever you need.

"""


def answer_section() -> str:
    """The answer paragraph of the single-agent prompt, verbatim (same output contract)."""
    text = P.system_prompt("none", with_l3=False)
    return text[text.index("Answer."):]


def system_prompt(raw_tables: bool = True) -> str:
    intro = HARNESS_INTRO
    if not raw_tables:
        intro = intro.replace(", and the raw metrics, logs and traces of the same window "
                              "(times in seconds relative to time 0)", "")
    return intro + answer_section()


def _obj(props: dict, required: list[str]) -> dict:
    return {"type": "object", "properties": props, "required": required,
            "additionalProperties": False}


_ENTITY = {"type": "string", "description": "Canonical entity name, as in the case input."}

L0_SPECS: list[dict[str, Any]] = [
    {"name": "list_services",
     "description": "Candidate services, the other entities with their kind, and the "
                    "user-facing entry service.",
     "parameters": _obj({}, [])},
    {"name": "get_l0_summary",
     "description": "Evidence summary. Without an entity: the entities with an anomaly, with "
                    "their kind and onset (s from time 0), and every evidence item with its "
                    "id. With an entity: everything the summary has for it: anomaly onset, "
                    "anomalous metric series, log templates with counts, observed call edges "
                    "with counts and latency.",
     "parameters": _obj({"entity": {"type": "string",
                                    "description": "Canonical entity name, as in the case "
                                                   "input. Optional."}}, [])},
]
RAW_SPECS: list[dict[str, Any]] = [
    {"name": "query_metrics",
     "description": f"Raw metric series of one entity. Per series: mean, min and max in the "
                    f"normal and anomalous windows and {METRIC_BIN_S} s bin means over both "
                    f"windows. At most {MAX_METRIC_COLUMNS} series per call; narrow with "
                    f"'contains'.",
     "parameters": _obj({"entity": _ENTITY,
                         "contains": {"type": "string",
                                      "description": "Keep series whose name contains this "
                                                     "text (case-insensitive). Optional."}},
                        ["entity"])},
    {"name": "query_logs",
     "description": "Raw log lines of one entity in one window: total line counts per window "
                    "and the most frequent distinct messages with their count and first time.",
     "parameters": _obj({"entity": _ENTITY,
                         "window": {"type": "string", "enum": ["normal", "anomalous"],
                                    "description": "Default anomalous."},
                         "contains": {"type": "string",
                                      "description": "Keep lines containing this text "
                                                     "(case-insensitive). Optional."},
                         "limit": {"type": "integer",
                                   "description": f"Distinct messages to return, at most "
                                                  f"{MAX_LOG_LINES}. Default "
                                                  f"{DEFAULT_LOG_LINES}."}},
                        ["entity"])},
    {"name": "query_traces",
     "description": "Raw spans of one entity, grouped: calls into it by caller and operation, "
                    "and calls out of it by callee. Per group and window: span count, p50 and "
                    "p99 duration (us) and spans with a non-OK status.",
     "parameters": _obj({"entity": _ENTITY}, ["entity"])},
]


def _num(x: Any) -> float | None:
    if x is None:
        return None
    x = float(x)
    return round(x, 6) if math.isfinite(x) else None


class RawTables:
    """Lazy, windowed reader of one case's raw tables (``metrics.csv``, ``logs.csv``,
    ``traces.csv``). Files are read on first use and kept for the case."""

    def __init__(self, case_dir: Path, system: str, t0: float, w_n: int, w_a: int):
        self.dir, self.system, self.t0, self.w_n, self.w_a = Path(case_dir), system, t0, w_n, w_a
        self._frames: dict[str, Any] = {}

    def available(self, table: str) -> bool:
        return (self.dir / f"{table}.csv").exists()

    def _window(self, df, rel):
        keep = (rel >= -self.w_n) & (rel < self.w_a)
        df = df.loc[keep].copy()
        df["rel"] = rel[keep]
        return df

    def frame(self, table: str):
        if table in self._frames:
            return self._frames[table]
        import pandas as pd
        path = self.dir / f"{table}.csv"
        if not path.exists():
            self._frames[table] = None
            return None
        if table == "metrics":
            df = pd.read_csv(path)
            df = df[df["time"].notna()]
            rel = df["time"].to_numpy(dtype=float) - self.t0
        elif table == "logs":
            from agent_v2.evidence.logs import read_logs
            df = read_logs(path)
            rel = df["timestamp"].to_numpy(dtype=float) / 1e9 - self.t0
        elif table == "traces":
            from agent_v2.evidence.entities import canonical_trace_service
            from agent_v2.evidence.traces import read_traces
            df = read_traces(path)
            rel = pd.to_numeric(df["startTime"], errors="coerce").to_numpy(dtype=float) / 1e6 \
                - self.t0
            df = self._window(df, rel)
            df["svc"] = [canonical_trace_service(self.system, str(s)) for s in df["serviceName"]]
            df["duration"] = pd.to_numeric(df["duration"], errors="coerce")
            parent = df.drop_duplicates("spanID").set_index("spanID")["svc"]
            df["psvc"] = df["parentSpanID"].map(parent)
            self._frames[table] = df
            return df
        else:
            raise ValueError(f"unknown table {table!r}")
        df = self._window(df, rel)
        self._frames[table] = df
        return df


class HarnessTools:
    def __init__(self, cache: dict, raw: RawTables | None):
        self.cache, self.raw = cache, raw
        self.entities = set(cache["entities"]) | set(cache["candidates"])
        # L0 reads reuse the evidence tools (same data the other arms see); L3 is never used.
        self._l0 = EvidenceTools(cache, tol=0.0)

    def specs(self) -> list[dict[str, Any]]:
        return L0_SPECS + (RAW_SPECS if self.raw is not None else [])

    def names(self) -> set[str]:
        return {s["name"] for s in self.specs()}

    def _entity(self, args: dict, allowed: set[str]) -> str:
        extra = set(args) - allowed
        if extra:
            raise ValueError(f"unexpected arguments {sorted(extra)}")
        e = args.get("entity")
        if not isinstance(e, str) or e not in self.entities:
            raise ValueError(f"unknown entity {e!r}: use a canonical name from the case input")
        return e

    def call(self, tool: str, args: dict) -> Any:
        if tool not in self.names():
            raise ValueError(f"tool {tool!r} is not available")
        args = args or {}
        if tool == "list_services":
            if args:
                raise ValueError("list_services takes no arguments")
            c = self.cache
            return {"candidates": sorted(c["candidates"]), "entry_service": c["sli"],
                    "other_entities": [{"name": n, "kind": v["kind"]}
                                       for n, v in sorted(c["entities"].items())
                                       if n not in c["candidates"]]}
        if tool == "get_l0_summary":
            if "entity" not in args:
                if args:
                    raise ValueError(f"unexpected arguments {sorted(args)}")
                return P.evidence_summary(self.cache)
            e = self._entity(args, {"entity"})
            if e not in self.cache["entities"]:
                return {"entity": e, "onset": None, "note": "no evidence computed for it"}
            a = {"entity": e}
            return {"entity": e, "kind": self.cache["entities"][e]["kind"],
                    "onset": self.cache["entities"][e]["onset"],
                    "metric_series": self._l0.call("get_metric_evidence", a)["series"],
                    "log_templates": self._l0.call("get_log_evidence", a)["templates"],
                    "trace_edges": self._l0.call("get_trace_evidence", a)["edges"]}
        if tool == "query_metrics":
            return self.query_metrics(self._entity(args, {"entity", "contains"}),
                                      str(args.get("contains") or ""))
        if tool == "query_logs":
            e = self._entity(args, {"entity", "window", "contains", "limit"})
            window = args.get("window") or "anomalous"
            if window not in ("normal", "anomalous"):
                raise ValueError("window must be 'normal' or 'anomalous'")
            limit = args.get("limit", DEFAULT_LOG_LINES)
            if not isinstance(limit, int) or isinstance(limit, bool) or limit < 1:
                raise ValueError("limit must be a positive integer")
            return self.query_logs(e, window, str(args.get("contains") or ""),
                                   min(limit, MAX_LOG_LINES))
        if tool == "query_traces":
            return self.query_traces(self._entity(args, {"entity"}))
        raise ValueError(f"unknown tool {tool!r}")

    # --- raw tables --------------------------------------------------------------------
    def query_metrics(self, entity: str, contains: str) -> dict:
        import numpy as np
        import pandas as pd
        df = self.raw.frame("metrics")
        if df is None:
            return {"entity": entity, "available": False}
        prefix = f"{entity}_"
        cols = sorted(c for c in df.columns if c.startswith(prefix)
                      and contains.lower() in c[len(prefix):].lower())
        rel = df["rel"].to_numpy(dtype=float)
        normal, bins = rel < 0, np.floor(rel / METRIC_BIN_S).astype(np.int64)
        series = []
        for col in cols[:MAX_METRIC_COLUMNS]:
            v = pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)
            row: dict[str, Any] = {"series": col[len(prefix):]}
            for name, mask in (("normal", normal), ("anomalous", ~normal)):
                x = v[mask & ~np.isnan(v)]
                row[name] = ({"mean": _num(x.mean()), "min": _num(x.min()), "max": _num(x.max())}
                             if len(x) else None)
            row["bins"] = [{"t": int(b) * METRIC_BIN_S,
                            "mean": _num(np.nanmean(v[bins == b]))
                            if np.any(~np.isnan(v[bins == b])) else None}
                           for b in sorted(set(bins.tolist()))]
            series.append(row)
        return {"entity": entity, "available": True, "bin_s": METRIC_BIN_S,
                "n_series": len(cols), "returned": len(series),
                "not_returned": [c[len(prefix):] for c in cols[MAX_METRIC_COLUMNS:]],
                "series_stats": series}

    def query_logs(self, entity: str, window: str, contains: str, limit: int) -> dict:
        df = self.raw.frame("logs")
        if df is None:
            return {"entity": entity, "available": False}
        d = df[df["container_name"] == entity]
        counts = {"normal": int((d["rel"] < 0).sum()), "anomalous": int((d["rel"] >= 0).sum())}
        w = d[d["rel"] < 0] if window == "normal" else d[d["rel"] >= 0]
        if contains:
            w = w[w["message"].str.contains(contains, case=False, regex=False, na=False)]
        g = w.groupby("message", sort=False)["rel"].agg(["count", "min"]).reset_index()
        g = g.sort_values(["count", "min", "message"], ascending=[False, True, True],
                          kind="mergesort")
        lines = [{"message": str(r.message)[:MAX_LOG_CHARS], "count": int(r.count),
                  "first_t": round(float(r.min), 3)} for r in g.head(limit).itertuples()]
        return {"entity": entity, "available": True, "window": window,
                "line_counts": counts, "matching_lines": int(len(w)),
                "distinct_messages": int(len(g)), "messages": lines}

    def query_traces(self, entity: str) -> dict:
        import numpy as np
        df = self.raw.frame("traces")
        if df is None:
            return {"entity": entity, "available": False}
        ok = {"", "0", "0.0"}

        def stats(g) -> dict:
            out = {}
            for name, part in (("normal", g[g["rel"] < 0]), ("anomalous", g[g["rel"] >= 0])):
                dur = part["duration"].dropna().to_numpy(dtype=float)
                out[name] = {"spans": int(len(part)),
                             "p50_us": _num(np.percentile(dur, 50)) if len(dur) else None,
                             "p99_us": _num(np.percentile(dur, 99)) if len(dur) else None,
                             "non_ok": int((~part["statusCode"].astype(str).isin(ok)).sum())}
            return out

        inc = df[(df["svc"] == entity) & (df["psvc"] != entity)].copy()
        inc["caller"] = inc["psvc"].fillna("(root)")
        out_ = df[(df["psvc"] == entity) & (df["svc"] != entity)]
        incoming = [{"caller": c, "operation": op, **stats(g)}
                    for (c, op), g in inc.groupby(["caller", "operationName"], sort=True)]
        outgoing = [{"callee": c, **stats(g)} for c, g in out_.groupby("svc", sort=True)]
        key = lambda r: -(r["normal"]["spans"] + r["anomalous"]["spans"])   # noqa: E731
        incoming.sort(key=key)
        outgoing.sort(key=key)
        return {"entity": entity, "available": True,
                "incoming": incoming[:MAX_TRACE_GROUPS], "n_incoming": len(incoming),
                "outgoing": outgoing[:MAX_TRACE_GROUPS], "n_outgoing": len(outgoing)}


class SimpleHarness(SingleAgent):
    """The single-agent loop with the harness tools and prompt, without knowledge or L3.

    The graph, budget checks, tool accounting, forced last call and strict finalize are the
    inherited ones; only the tool set, the prompt and the tool dispatch change.
    """

    def __init__(self, chat_model: Any, cache: dict, budgets: Budgets,
                 raw: RawTables | None = None, guard: Callable[[Any], None] | None = None,
                 clock: Callable[[], float] = time.monotonic):
        self.model, self.knowledge, self.cache = chat_model, None, cache
        self.budgets, self.with_l3, self.clock = budgets, False, clock
        self.back_map = None    # B2 never runs perturbed (raw tables are not renamed)
        self.guard = guard or (lambda obj: None)
        self.evidence = None              # L3 is never run (with_l3 is False)
        self.system = cache["system"]
        self.case_id = cache["case_id"]
        self.tools = HarnessTools(cache, raw)
        self.knowledge_names: set[str] = set()
        self.tool_specs = self.tools.specs()
        self.system_prompt = system_prompt(raw is not None)
        self._bound = chat_model.bind_tools([_openai_tool(s) for s in self.tool_specs])
        self._t0: float | None = None
        self.graph = self._build()

    def _run_tool(self, name: str, args: dict, verdicts: list) -> dict:
        try:
            return {"ok": True, "result": self.tools.call(name, args)}
        except (ValueError, KeyError, TypeError) as e:
            return {"ok": False, "error": str(e)}


def prompt_texts() -> str:
    """Everything fixed the harness shows the model (for the run's config hash)."""
    import json
    return system_prompt(True) + system_prompt(False) + json.dumps(L0_SPECS + RAW_SPECS,
                                                                   sort_keys=True)


def build(chat_model: Any, cache: dict, budgets: Budgets, case_dir: Path | None,
          raw_tables: bool, guard: Callable[[Any], None] | None = None) -> SimpleHarness:
    """Harness for one case. With ``raw_tables`` the case directory must exist: a missing
    one is an error of the case, never a silent fallback to the L0-only variant."""
    raw = None
    if raw_tables:
        from agent_v2.data.rcaeval import read_inject_time
        from agent_v2.evidence.params import VARIANTS
        if case_dir is None or not Path(case_dir).is_dir():
            raise FileNotFoundError("raw tables requested but the case directory is missing; "
                                    "pass --data-root")
        w = cache["window"]
        anchor = VARIANTS[cache.get("variant", "main")]["anchor"]
        raw = RawTables(Path(case_dir), cache["system"], read_inject_time(Path(case_dir)) + anchor,
                        int(w["w_n"]), int(w["w_a"]))
    return SimpleHarness(chat_model, cache, budgets, raw=raw, guard=guard)
