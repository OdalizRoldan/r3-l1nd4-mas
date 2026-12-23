"""``rag`` backend: the five knowledge tools answered by retrieval (spec 007 plan §5, RDS-041).

Each tool call becomes one natural-language query built from the tool name and its
arguments; the top-k chunks of the RAG corpus are returned as the result text, each headed
by its file path and line range. The backend does not parse, filter or summarise the chunks:
reading them is the agent's job, as in any RAG baseline.

Arguments are checked exactly as in the ``kg`` backend (canonical names, same errors). The
query templates name only the tool's intent and the entities passed in, never the system.

Boilerplate (RCE-011): the lines of the standard license header (copyright line, Apache 2.0
notice) are removed from the chunk text shown to the model. One fixed rule for every system
and file; retrieval itself is unchanged, so the same chunks are returned, only without the
header lines, which carry no information about the system and cost input tokens.

Retrieval variants (RDS-044, approved by the author 2026-12-22; ``RAG_VARIANTS``):

- ``dense_v0``: the RDS-041/042 behaviour, dense (exact cosine) top-k only;
- ``hybrid_v1`` (R1): the dense ranking fused with a code-aware BM25 ranking over the same
  chunks by reciprocal rank fusion, constant 60 (``agent_v2/knowledge/rag/lexical.py``);
- ``hybrid_qexp_v4`` (R1 + R4): as ``hybrid_v1``, with the lexical query expanded into the
  identifier variants of each entity name. **Default for every arm using RAG.**

Every variant returns at most k = 5 chunks in the same result shape, and every variant is
bounded by the same cap on returned characters per call (``MAX_RESULT_CHARS``): chunks are
kept in rank order; the first chunk that does not fit is cut at a line boundary and marked,
and the rest are dropped. The returned characters of each call are logged in ``call_log``
(and per case by the runner, ``knowledge_results``).
"""
from __future__ import annotations

import re

import numpy as np

from agent_v2.knowledge.interface import (TOOL_SPECS, EntityNames, KnowledgeBackend, ToolResult,
                                          load_kg, validate_args)

DEFAULT_K = 5
# Per-call cap on the characters of the returned chunk texts (after the license filter),
# equal for all variants. Fixed on 2026-12-22 before any hybrid run: about twice the mean
# dense_v0 result on the RDS-042 queries (OB 6.2k, TT 6.5k characters) and below the
# largest possible five-chunk result; it binds only when long-line chunks are retrieved.
MAX_RESULT_CHARS = 12000
TRUNCATION_MARK = "[truncated: per-call character cap]"
RAG_VARIANTS = {
    "dense_v0": {"dense": True, "lexical": False, "expand": False},
    "hybrid_v1": {"dense": True, "lexical": True, "expand": False},
    "hybrid_qexp_v4": {"dense": True, "lexical": True, "expand": True},
}
# Lexical-only rankings: diagnostics for the retrieval check, never an arm.
DIAGNOSTIC_VARIANTS = {
    "bm25_v1": {"dense": False, "lexical": True, "expand": False},
    "bm25_qexp_v4": {"dense": False, "lexical": True, "expand": True},
}
DEFAULT_VARIANT = "hybrid_qexp_v4"
ENTITY_ARGS = ("service", "source", "target")

QUERIES = {
    "get_dependencies": ("Which services, operations and data stores does {service} call or "
                         "connect to? Client calls, service addresses and database connection "
                         "settings of {service}."),
    "get_dependents": ("Which services call {service} or use it? Code or configuration in other "
                       "services that references {service}."),
    "get_paths": ("How does {source} reach {target}, directly or through other services? Calls "
                  "made by {source} and calls into {target}."),
    "get_datastores": ("Which databases or caches does {service} read or write? Database "
                       "driver, connection and data store configuration of {service}."),
    "describe_service": ("What does {service} do? Operations exposed by {service}, its API "
                         "contract, implementation language and deployment."),
}


_LICENSE_LINE = re.compile(
    r"^\s*(?:#|//|/?\*+|<!--)?\s*(?:"
    r"Copyright (?:\(c\) )?\d{4}.*|"
    r"Licensed under the Apache License.*|"
    r"you may not use this file except in compliance with the License\.?|"
    r"You may obtain a copy of the License at|"
    r"https?://www\.apache\.org/licenses/LICENSE-2\.0|"
    r"Unless required by applicable law or agreed to in writing, software|"
    r"distributed under the License is distributed on an \"AS IS\" BASIS,|"
    r"WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied\.|"
    r"See the License for the specific language governing permissions and|"
    r"limitations under the License\.?"
    r")\s*(?:\*/|-->)?\s*$")
_BLANK_COMMENT = re.compile(r"^\s*(?:#|//|/?\*+/?)?\s*$")


def strip_license(text: str) -> str:
    """Remove license-header lines from a chunk, keeping its ``File:`` heading line and
    collapsing the comment-only blank lines the header leaves behind."""
    lines = text.splitlines()
    head, body = lines[:1], lines[1:]
    if not any(_LICENSE_LINE.match(l) for l in body):
        return text
    kept = [l for l in body if not _LICENSE_LINE.match(l)]
    while kept and _BLANK_COMMENT.match(kept[0]):
        kept.pop(0)
    return "\n".join(head + kept)


def build_query(tool: str, args: dict) -> str:
    """Dense query (and the base of the lexical query): the tool's template."""
    return QUERIES[tool].format(**args)


def lexical_query(tool: str, args: dict, expand: bool) -> str:
    """BM25 query: the template text, plus the R4 variants of each entity argument."""
    from agent_v2.knowledge.rag.lexical import expand_query
    text = build_query(tool, args)
    return expand_query(text, [args[a] for a in ENTITY_ARGS if a in args]) if expand else text


def variant_spec(variant: str, diagnostic: bool = False) -> dict:
    table = {**RAG_VARIANTS, **(DIAGNOSTIC_VARIANTS if diagnostic else {})}
    if variant not in table:
        raise ValueError(f"unknown rag variant {variant!r}; expected one of {sorted(table)}")
    return table[variant]


def rank_chunks(index, embedder, bm25, tool: str, args: dict, variant: str,
                diagnostic: bool = False, query_vec=None) -> list[int]:
    """Full ranking (chunk indices, best first) of one tool call under ``variant``.

    Dense: every chunk by exact cosine, ties by chunk order (as ``VectorIndex.search``).
    Lexical: chunks with a positive BM25 score. Both: reciprocal rank fusion."""
    from agent_v2.knowledge.rag.lexical import rrf
    spec = variant_spec(variant, diagnostic)
    rankings = []
    if spec["dense"]:
        qv = query_vec if query_vec is not None else embedder.embed_query(build_query(tool, args))
        scores = index.vectors @ np.asarray(qv, dtype=np.float32)
        rankings.append([int(i) for i in np.argsort(-scores, kind="stable")])
    if spec["lexical"]:
        rankings.append(bm25.ranking(lexical_query(tool, args, spec["expand"])))
    return rankings[0] if len(rankings) == 1 else rrf(rankings)


def cap_lines(texts: list[str], refs: list[str],
              max_chars: int) -> tuple[list[str], list[str], bool]:
    """Keep chunks in rank order within ``max_chars`` (the mark included); cut the first
    overflowing chunk at a line boundary, keeping it only if its header and at least one
    line fit, and drop the rest. Returns (texts, refs, truncated)."""
    out, kept, used = [], [], 0
    for text, ref in zip(texts, refs):
        if used + len(text) <= max_chars:
            out.append(text)
            kept.append(ref)
            used += len(text)
            continue
        room = max_chars - used - len(TRUNCATION_MARK) - 1
        cut, n = [], 0
        for line in text.split("\n"):
            add = len(line) + (1 if cut else 0)
            if n + add > room:
                break
            n += add
            cut.append(line)
        if len(cut) >= 2:
            out.append("\n".join(cut) + "\n" + TRUNCATION_MARK)
            kept.append(ref)
        return out, kept, True
    return out, kept, False


class RAGBackend(KnowledgeBackend):
    name = "rag"

    def __init__(self, system: str, embedder=None, index=None, k: int = DEFAULT_K,
                 embedder_id: str | None = None, kg: dict | None = None,
                 candidates: frozenset[str] | None = None, variant: str = DEFAULT_VARIANT,
                 max_result_chars: int = MAX_RESULT_CHARS):
        """Perturbed runs pass the renamed ``kg`` (names only), its ``candidates`` and the
        renamed ``index`` (agent_v2/perturbation/apply.py); the BM25 index is built from the
        index's own (renamed) chunks and the expansion runs on the renamed names."""
        super().__init__(system)
        self.variant = variant
        self.spec = variant_spec(variant)
        self.max_result_chars = int(max_result_chars)
        if self.max_result_chars <= 0:
            raise ValueError("max_result_chars must be positive")
        self.names = EntityNames.from_kg(kg if kg is not None else load_kg(self.system), candidates)
        if index is None:
            from agent_v2.knowledge.rag.index import load_index
            if embedder_id is None:
                raise ValueError("rag backend needs an index or an embedder_id")
            index = load_index(self.system, embedder_id)
        if embedder is None:
            from agent_v2.knowledge.rag.embedders import make_embedder
            embedder = make_embedder(index.manifest["embedder"]["id"])
        if embedder.id != index.manifest["embedder"]["id"]:
            raise ValueError(f"index built with {index.manifest['embedder']['id']!r}, "
                             f"query embedder is {embedder.id!r}")
        self.embedder, self.index, self.k = embedder, index, k
        self.bm25 = None
        if self.spec["lexical"]:
            from agent_v2.knowledge.rag.lexical import BM25Index
            self.bm25 = BM25Index.build([c.text for c in index.chunks])
        self.call_log: list[dict] = []

    def describe(self) -> dict:
        from agent_v2.knowledge.rag import lexical as L
        d = {"variant": self.variant, **self.spec, "k": self.k,
             "max_result_chars": self.max_result_chars,
             "chunks_sha256": self.index.manifest.get("chunks_sha256")}
        if self.bm25 is not None:
            d["bm25"] = self.bm25.describe()
            d["rrf_k"] = L.RRF_K
        if self.spec["expand"]:
            d["expansion"] = {"service_suffix": L.SERVICE_SUFFIX,
                              "env_suffixes": list(L.ENV_SUFFIXES)}
        return d

    def expansions(self) -> dict[str, list[str]]:
        """R4 variants of every entity name this backend accepts (leak-gate surface)."""
        if not self.spec["expand"]:
            return {}
        from agent_v2.knowledge.rag.lexical import name_variants
        return {n: name_variants(n) for n in sorted(self.names.to_node)}

    def tool_specs(self):
        return TOOL_SPECS

    def call(self, tool: str, args: dict) -> ToolResult:
        err = validate_args(self.names, tool, args)
        if err:
            return ToolResult(tool, dict(args) if isinstance(args, dict) else {}, False, error=err)
        qargs = {k: v for k, v in args.items() if k != "max_hops"}
        top = rank_chunks(self.index, self.embedder, self.bm25, tool, qargs, self.variant)[:self.k]
        chunks = [self.index.chunks[i] for i in top]
        lines, refs, truncated = cap_lines([strip_license(c.text) for c in chunks],
                                           [c.id for c in chunks], self.max_result_chars)
        chars = sum(len(x) for x in lines)
        self.call_log.append({"tool": tool, "n_chunks": len(lines), "chars": chars,
                              "approx_tokens": -(-chars // 4), "truncated": truncated})
        return ToolResult(tool, dict(args), True, lines=lines, refs=refs)
