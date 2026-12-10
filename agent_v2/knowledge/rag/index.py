"""Exact vector index for the RAG corpus (RDS-041).

Exact cosine search over a dense matrix (no approximate index), so retrieval is a pure
function of the stored vectors and the query vector: the same query returns the same chunks
in every run. Ties are broken by chunk order.

On disk, per system and embedder, under ``experiments/v2/rag/cache/<system>/<embedder>/``
(not versioned; rebuilt from the pinned checkout):

- ``chunks.jsonl``: the chunks, in index order;
- ``vectors.npy``: float32, L2-normalised, one row per chunk;
- ``manifest.json``: corpus manifest, embedder description, sha256 of both files.

The manifest (without the file list) is also written to ``experiments/v2/rag/<system>/
index_<embedder>.json``, which is versioned and records what each run retrieved from.

Usage::

    uv run python -m agent_v2.knowledge.rag.index --system OB \\
        --source-root ../third_party/microservices-demo-v0.9.0 --embedder nomic-embed-text
"""
from __future__ import annotations

import argparse
import hashlib
import json
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from agent_v2.knowledge.interface import ROOT, short_system
from agent_v2.knowledge.rag.corpus import Chunk, build_corpus
from agent_v2.knowledge.rag.embedders import Embedder, default_cache_dir, make_embedder


def _file_sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@dataclass
class VectorIndex:
    chunks: list[Chunk]
    vectors: np.ndarray
    manifest: dict

    def search(self, query_vec: np.ndarray, k: int) -> list[tuple[Chunk, float]]:
        scores = self.vectors @ np.asarray(query_vec, dtype=np.float32)
        # Stable sort on -score keeps chunk order among equal scores.
        order = np.argsort(-scores, kind="stable")[:k]
        return [(self.chunks[i], float(scores[i])) for i in order]


def index_dir(system: str, embedder_id: str, cache: Path | None = None) -> Path:
    return (cache or default_cache_dir()) / short_system(system).lower() / embedder_id


def build_index(system: str, source_root: Path, embedder: Embedder,
                cache: Path | None = None) -> VectorIndex:
    chunks, corpus = build_corpus(system, source_root)
    t0 = time.time()
    vecs = embedder.embed_documents([c.text for c in chunks])
    if vecs.shape[0] != len(chunks):
        raise RuntimeError(f"embedder returned {vecs.shape[0]} vectors for {len(chunks)} chunks")
    out = index_dir(system, embedder.id, cache)
    out.mkdir(parents=True, exist_ok=True)
    with (out / "chunks.jsonl").open("w", encoding="utf-8", newline="\n") as f:
        for c in chunks:
            f.write(json.dumps(c.to_dict(), ensure_ascii=False) + "\n")
    np.save(out / "vectors.npy", vecs.astype(np.float32))
    manifest = {"system": corpus["system"], "embedder": embedder.describe(),
                "dims": int(vecs.shape[1]), "embed_seconds": round(time.time() - t0, 1),
                "chunks_sha256": _file_sha(out / "chunks.jsonl"),
                "vectors_sha256": _file_sha(out / "vectors.npy"),
                "corpus": corpus}
    (out / "manifest.json").write_text(json.dumps(manifest, indent=1), encoding="utf-8")
    summary = {k: v for k, v in manifest.items() if k != "corpus"}
    summary["corpus"] = {k: v for k, v in corpus.items() if k != "files"}
    summary["corpus"]["files_sha256"] = hashlib.sha256(
        json.dumps(corpus["files"], sort_keys=True).encode()).hexdigest()
    rec = ROOT / "experiments/v2/rag" / corpus["system"].lower() / f"index_{embedder.id}.json"
    rec.parent.mkdir(parents=True, exist_ok=True)
    rec.write_text(json.dumps(summary, indent=1) + "\n", encoding="utf-8")
    return VectorIndex(chunks, vecs, manifest)


def load_index(system: str, embedder_id: str, cache: Path | None = None) -> VectorIndex:
    d = index_dir(system, embedder_id, cache)
    manifest = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    for name, key in (("chunks.jsonl", "chunks_sha256"), ("vectors.npy", "vectors_sha256")):
        if _file_sha(d / name) != manifest[key]:
            raise ValueError(f"{d / name} does not match its manifest; rebuild the index")
    chunks = [Chunk(**json.loads(line)) for line in
              (d / "chunks.jsonl").read_text(encoding="utf-8").splitlines() if line]
    vecs = np.load(d / "vectors.npy")
    return VectorIndex(chunks, vecs, manifest)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--system", required=True)
    p.add_argument("--source-root", required=True, type=Path)
    p.add_argument("--embedder", required=True)
    a = p.parse_args(argv)
    idx = build_index(a.system, a.source_root, make_embedder(a.embedder))
    m = idx.manifest
    print(f"{m['system']} {a.embedder}: {m['corpus']['n_files']} files, {len(idx.chunks)} chunks, "
          f"dims {m['dims']}, {m['embed_seconds']} s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
