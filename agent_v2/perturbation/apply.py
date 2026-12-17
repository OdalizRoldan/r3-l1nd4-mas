"""Apply a neutral rename map to every channel a model sees (spec 007 plan §9; RDS-063).

Each function returns the renamed artifact and runs the rename leak gate on it
(``leak_test.assert_no_rename_leak`` with ``rename_tokens`` of the original KG): an
artifact with any original name left raises before it can reach a model.

Channels:

- **KG** (``rename_kg``): the export as used by the ``kg_text`` backend and by
  ``EntityNames``; node labels become the camel form (``Svc03``) so the Cypher writer still
  accepts them. Structural fields (``system``, ``kg_version``, counts, source pin) are kept:
  ``system`` stays ``RE2-OB``/``RE2-TT`` because the loaders key on it.
  ``kg_cypher`` renders the renamed KG for a Memgraph load. **Never load it into the
  unperturbed stacks** (Bolt 7689 OB, 7691 TT): ``agent_v2/kg/cli.py load`` clears the graph
  of the same ``system`` first, so it would replace the real graph. A perturbed run needs its
  own stack (a copy of ``infrastructure/memgraph-rcaeval-ob/`` with another volume and,
  e.g., Bolt 7692 / Lab 3005), loaded with that Cypher, and a ``KGBackend`` built with
  ``kg=renamed, candidates=renamed_candidates(...)`` and an executor bound to that port.
- **RAG** (``rename_chunks``, ``build_renamed_index``): chunk texts, paths and ids are
  renamed; vectors must be recomputed, so the renamed index is embedded again with an
  injected embedder and written under ``<cache>/neutral/<sys>/<embedder>/``, where
  ``load_index(system, embedder_id, cache=<cache>/neutral)`` finds it.
- **L0 cache** (``rename_l0``): entity keys, metric names, log templates, span service
  names, ``g_obs`` pairs, pre-ranking and evidence ids. ``case_id``, ``system``,
  ``variant`` and ``window`` are copied unchanged (opaque or structural).
- **Prompts / case inputs** (``rename_input``, ``renamed_candidates``): any JSON-like input,
  and the closed candidate set in neutral names.

Scoring maps back with ``closed_set.validate(..., back_map=rmap.back_map)``.
"""
from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Iterable

import numpy as np

from agent_v2.evidence.entities import CANDIDATES
from agent_v2.kg.cypher import _LABEL, to_cypher
from agent_v2.knowledge.interface import short_system
from agent_v2.knowledge.rag.corpus import Chunk
from agent_v2.perturbation.leak_test import assert_no_rename_leak, rename_tokens
from agent_v2.perturbation.rename_map import LEVEL, RenameMap, Rewriter, camel

KG_KEEP = frozenset({"system", "kg_version", "profile_sha256", "source", "excluded_sources",
                     "n_nodes", "n_edges", "edge_counts"})
L0_KEEP = frozenset({"case_id", "system", "variant", "window"})


def gate(obj: Any, kg: dict, system: str | None = None) -> None:
    """The rename leak gate, with the original KG's token list."""
    assert_no_rename_leak(obj, rename_tokens(kg, short_system(system or kg["system"])))


def renamed_candidates(system: str, rmap: RenameMap) -> frozenset[str]:
    return frozenset(rmap.forward(c) for c in CANDIDATES[short_system(system)])


def rename_kg(kg: dict, rmap: RenameMap) -> dict:
    rw = Rewriter(rmap)
    out = rw.obj(kg, keep=KG_KEEP)
    for n in out["nodes"]:
        if not _LABEL.match(n["label"]):
            n["label"] = camel(n["label"])
    gate(out, kg, rmap.system)
    return out


def kg_cypher(renamed_kg: dict) -> str:
    """Cypher for a separate perturbed stack; see the module docstring before loading."""
    return to_cypher(renamed_kg)


def rename_chunks(chunks: Iterable[Chunk], rmap: RenameMap, kg: dict) -> list[Chunk]:
    rw = Rewriter(rmap)
    out = []
    for c in chunks:
        path = rw.text(c.path)
        out.append(Chunk(f"{path}:{c.start}-{c.end}", path, c.start, c.end, c.source,
                         rw.text(c.text)))
    gate([c.to_dict() for c in out], kg, rmap.system)
    return out


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build_renamed_index(system: str, rmap: RenameMap, kg: dict, embedder,
                        cache: Path | None = None, source_embedder_id: str | None = None):
    """Rename the cached chunks of ``<cache>/<sys>/<source_embedder_id>`` and embed them
    again with ``embedder``; written to ``<cache>/neutral/<sys>/<embedder.id>/``."""
    from agent_v2.knowledge.rag.embedders import default_cache_dir
    from agent_v2.knowledge.rag.index import VectorIndex, index_dir, load_index
    cache = cache or default_cache_dir()
    src = load_index(system, source_embedder_id or embedder.id, cache)
    chunks = rename_chunks(src.chunks, rmap, kg)
    t0 = time.time()
    vecs = np.asarray(embedder.embed_documents([c.text for c in chunks]), dtype=np.float32)
    out = index_dir(system, embedder.id, cache / LEVEL)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "chunks.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for c in chunks:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
    np.save(out / "vectors.npy", vecs)
    manifest = {"system": short_system(system), "embedder": embedder.describe(),
                "dims": int(vecs.shape[1]), "embed_seconds": round(time.time() - t0, 1),
                "chunks_sha256": _sha(out / "chunks.jsonl"),
                "vectors_sha256": _sha(out / "vectors.npy"),
                "perturbation": {"level": LEVEL, "kg_sha256": rmap.kg_sha256,
                                 "source_chunks_sha256": src.manifest["chunks_sha256"]},
                "corpus": {k: v for k, v in src.manifest.get("corpus", {}).items() if k != "files"}}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    return VectorIndex(chunks, vecs, manifest)


def rename_l0(entry: dict, rmap: RenameMap, kg: dict) -> dict:
    out = Rewriter(rmap).obj(entry, keep=L0_KEEP)
    gate(out, kg, rmap.system)
    return out


def rename_input(obj: Any, rmap: RenameMap, kg: dict) -> Any:
    """Prompts and case inputs (any JSON-like object or string)."""
    out = Rewriter(rmap).obj(obj)
    gate(out, kg, rmap.system)
    return out
