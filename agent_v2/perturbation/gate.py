"""Rename leak gate for perturbed runs, as the runner applies it (spec 007 RDS-064, FR15).

A perturbed run (``runner --perturbation neutral``) feeds the model renamed artifacts: the
L0 cache entry (``apply.rename_l0``), a knowledge backend built on the renamed KG / renamed
RAG index, and the renamed candidate set. The gate has two stages, both hard:

1. **Preflight** (``preflight``), before the first LLM call of a case. Every channel the
   model can see is scanned for the original names (``leak_test.rename_tokens`` of the
   original KG export):

   - ``system_prompt`` and ``case_input`` (the two initial messages);
   - ``tool_specs`` (names, descriptions and JSON schemas bound to the model);
   - ``control_messages`` (budget note, not-confirmed note template);
   - ``l0_cache`` (the whole renamed L0 entry: everything the evidence tools can return);
   - ``knowledge`` (``knowledge_surface``: the full material a backend answers from:
     ``kg_text`` context, the renamed KG and its entity names, every RAG chunk with its
     path and id, the RAG BM25 vocabulary and query-expansion variants (RDS-044), and
     for ``kg`` a dump of every node and edge property in the Memgraph stack the
     executor is bound to).

   A hit raises ``LeakGateError`` naming the channel; the runner records the case as
   ``error`` and the model is never called.
2. **Runtime**: the runner's guard (``SingleAgent(guard=...)``) checks every model-visible
   text during the run, tool results included, against the label tokens plus the same
   rename tokens; a hit stops the case with ``error``.

The gate is on for every perturbed run. ``runner --disable-rename-leak-gate REASON`` turns it
off; the reason is printed, written to ``run.json`` and to every case record, and the flag
is refused on the test split. The non-perturbed condition is unaffected (label gate only).
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Mapping

from agent_v2.agents import prompts as P
from agent_v2.agents.single import LeakGateError
from agent_v2.knowledge.interface import KnowledgeBackend, short_system
from agent_v2.perturbation import apply as A
from agent_v2.perturbation.leak_test import rename_tokens, scan
from agent_v2.perturbation.rename_map import LEVEL, OUT_DIR, RenameMap, load_kg_export, load_map

CHANNELS = ("system_prompt", "case_input", "tool_specs", "control_messages", "l0_cache",
            "knowledge")

Q_DUMP_NODES = "MATCH (n {system: $system}) RETURN labels(n) AS labels, properties(n) AS props"
Q_DUMP_EDGES = ("MATCH (a {system: $system})-[r]->(b) "
                "RETURN type(r) AS type, properties(r) AS props")


def _kg_sha(kg: dict) -> str:
    return hashlib.sha256(json.dumps(kg, sort_keys=True).encode()).hexdigest()


@dataclass
class Perturbation:
    """One system's neutral rename map, the original KG it was built from and its tokens."""
    system: str
    rmap: RenameMap
    kg: dict
    tokens: list[str]
    renamed_kg: dict
    candidates: frozenset[str]
    _surface_ok: dict = field(default_factory=dict, repr=False)

    @classmethod
    def load(cls, system: str, map_dir: Path = OUT_DIR, kg: dict | None = None) -> "Perturbation":
        """Load the versioned map (sha256 checked against the manifest) and refuse it if it
        was built from another KG export than the current one."""
        s = short_system(system)
        rmap = load_map(s, map_dir)
        kg = kg if kg is not None else load_kg_export(s)
        if rmap.kg_sha256 and rmap.kg_sha256 != _kg_sha(kg):
            raise ValueError(f"the {s} rename map was built from another KG export; rebuild it "
                             "with agent_v2.perturbation.rename_map")
        return cls(s, rmap, kg, rename_tokens(kg, s), A.rename_kg(kg, rmap),
                   A.renamed_candidates(s, rmap))

    @property
    def back_map(self) -> Mapping[str, str]:
        return self.rmap.back_map

    def describe(self) -> dict:
        return {"level": LEVEL, "system": self.system, "kg_sha256": self.rmap.kg_sha256,
                "n_tokens": len(self.tokens)}

    def rename_cache(self, cache: dict) -> dict:
        try:
            return A.rename_l0(cache, self.rmap, self.kg)
        except AssertionError as e:          # apply.gate: a name survived the rewrite
            raise LeakGateError(f"rename leak in channel l0_cache: {e}") from None

    def backend(self, name: str, *, embedder_id: str | None = None, k: int | None = None,
                rag_cache: Path | None = None, kg_uri: str | None = None, executor=None,
                index=None, embedder=None, variant: str | None = None,
                max_result_chars: int | None = None) -> KnowledgeBackend:
        """The arm's knowledge backend on the renamed artifacts."""
        if name == "none":
            from agent_v2.knowledge.backends.none import NoneBackend
            return NoneBackend(self.system)
        if name == "kg_text":
            from agent_v2.knowledge.backends.kg_text import KGTextBackend
            return KGTextBackend(self.system, kg=self.renamed_kg, candidates=self.candidates)
        if name == "rag":
            from agent_v2.knowledge.backends.rag import RAGBackend
            if index is None:
                from agent_v2.knowledge.rag.embedders import default_cache_dir
                from agent_v2.knowledge.rag.index import load_index
                if embedder_id is None:
                    raise ValueError("a perturbed rag backend needs an embedder_id")
                index = load_index(self.system, embedder_id,
                                   cache=(rag_cache or default_cache_dir()) / LEVEL)
            kw = {key: v for key, v in (("k", k), ("variant", variant),
                                        ("max_result_chars", max_result_chars)) if v is not None}
            return RAGBackend(self.system, embedder=embedder, index=index, kg=self.renamed_kg,
                              candidates=self.candidates, **kw)
        if name == "kg":
            from agent_v2.knowledge.backends.kg import KGBackend
            if executor is None:
                if not kg_uri:
                    raise ValueError("a perturbed kg backend needs --perturbed-kg-uri: a "
                                     "separate Memgraph stack loaded with apply.kg_cypher")
                from agent_v2.knowledge.backends.kg import MemgraphExecutor
                executor = MemgraphExecutor(kg_uri, self.renamed_kg["system"])
            return KGBackend(self.system, executor=executor, kg=self.renamed_kg,
                             candidates=self.candidates)
        raise ValueError(f"unknown backend {name!r}")

    def check(self, channel: str, obj: Any) -> int:
        """Scan one channel; raise ``LeakGateError`` on any original name. Returns the
        number of hits (always 0 when it returns)."""
        hits = scan(obj, self.tokens)
        if hits:
            shown = "; ".join(f"{h.token!r} at {h.where}" for h in hits[:5])
            raise LeakGateError(f"rename leak in channel {channel} ({len(hits)} hits): {shown}")
        return 0

    def check_knowledge(self, backend: KnowledgeBackend) -> None:
        """The backend surface is the same for every case of a system: scanned once."""
        if self._surface_ok.get(id(backend)) is backend:
            return
        self.check("knowledge", knowledge_surface(backend))
        self._surface_ok[id(backend)] = backend

    def preflight(self, agent) -> dict:
        """Scan every channel of a constructed ``SingleAgent`` before it calls the model."""
        for ch, obj in agent_channels(agent).items():
            self.check(ch, obj)
        self.check_knowledge(agent.knowledge)
        return {"preflight": list(CHANNELS), "hits": 0}


def agent_channels(agent) -> dict[str, Any]:
    """Every static text a ``SingleAgent`` can put in front of the model, except the
    knowledge backend surface (``knowledge_surface``, scanned once per backend)."""
    return {"system_prompt": agent.system_prompt,
            "case_input": P.case_message(agent.cache),
            "tool_specs": agent.tool_specs,
            "control_messages": [P.BUDGET_NOTE, P.NOT_CONFIRMED_NOTE],
            "l0_cache": agent.cache}


def joined_words(term: str) -> list[str]:
    """Concatenations (lowercase, no separator) of every run of two or more contiguous words
    of an identifier (split on ``-``, ``_``, ``.`` and camel case)."""
    from agent_v2.knowledge.rag.lexical import _CAMEL_PARTS, _SEG
    w = [p.lower() for seg in _SEG.split(term) for p in _CAMEL_PARTS.findall(seg)]
    return ["".join(w[i:j]) for i in range(len(w)) for j in range(i + 2, len(w) + 1)]


def knowledge_surface(backend: KnowledgeBackend) -> Any:
    """The material a knowledge backend answers from (a superset of its tool results)."""
    out: dict[str, Any] = {"context": backend.context(), "tool_specs": backend.tool_specs()}
    names = getattr(backend, "names", None)
    if names is not None:
        out["entity_names"] = names.to_node
    index = getattr(backend, "index", None)
    if index is not None:
        out["chunks"] = [c.to_dict() for c in index.chunks]
    # RDS-044: the BM25 vocabulary (terms after identifier splitting, which can expose a name
    # glued inside a longer identifier) and the R4 query-expansion variants of every entity.
    # Multi-word identifiers are also scanned as the concatenations of their contiguous
    # words (``CART_SERVICE_ADDR`` -> ``cartservice``, ...), because the leak scan treats
    # ``_``/``-`` as boundaries and would not see ``cartservice`` in ``CART_SERVICE``.
    bm25 = getattr(backend, "bm25", None)
    if bm25 is not None:
        vocab = bm25.vocabulary()
        out["lexical_vocabulary"] = " ".join(vocab)
        out["lexical_vocabulary_joined"] = " ".join(sorted({j for t in vocab for j in joined_words(t)}))
    expansions = getattr(backend, "expansions", None)
    if callable(expansions):
        exp = expansions()
        out["query_expansion"] = exp
        out["query_expansion_joined"] = {n: sorted({j for v in vs for j in joined_words(v)})
                                         for n, vs in exp.items()}
    ex = getattr(backend, "ex", None)
    if ex is not None:
        system = getattr(backend, "kg_system", None)
        out["graph_nodes"] = ex.run(Q_DUMP_NODES, {"system": system})
        out["graph_edges"] = ex.run(Q_DUMP_EDGES, {"system": system})
    return out
