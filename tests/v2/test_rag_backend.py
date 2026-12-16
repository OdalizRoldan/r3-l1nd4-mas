"""RAG corpus and ``rag`` knowledge backend (spec 007 RDS-041).

Offline: a deterministic fake embedder (hashed bag of words) stands in for the real models,
so the tests check the plumbing (corpus = KG inputs, chunking, exact search, argument
checks, query templates), not retrieval quality (RDS-042 measures that).
"""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

import numpy as np
import pytest

from agent_v2.knowledge.backends.kg import KGBackend
from agent_v2.knowledge.backends.rag import QUERIES, RAGBackend, build_query
from agent_v2.knowledge.interface import TOOL_NAMES, TOOL_SPECS, make_backend
from agent_v2.knowledge.rag.corpus import (CANDIDATES_JSON, CHUNK_LINES, CHUNK_OVERLAP, Chunk,
                                           build_corpus, chunk_text)
from agent_v2.knowledge.rag.index import VectorIndex, build_index, load_index
from agent_v2.perturbation.leak_test import rename_tokens
from agent_v2.knowledge.interface import load_kg

import os

# Pinned source checkouts: $R3_THIRD_PARTY, else the nearest ancestor "third_party" folder.
THIRD_PARTY = Path(os.environ.get("R3_THIRD_PARTY") or next(
    (p / "third_party" for p in Path(__file__).resolve().parents if (p / "third_party").is_dir()),
    Path("third_party")))
SOURCES = {"OB": THIRD_PARTY / "microservices-demo-v0.9.0",
           "TT": THIRD_PARTY / "train-ticket-v0.1.0"}


class FakeEmbedder:
    id = "fake"

    def _vec(self, text: str) -> np.ndarray:
        v = np.zeros(256, dtype=np.float32)
        for w in re.findall(r"[a-z0-9-]+", text.lower()):
            v[int(hashlib.md5(w.encode()).hexdigest(), 16) % 256] += 1
        v[0] += 1e-3
        return v / np.linalg.norm(v)

    def embed_documents(self, texts):
        return np.stack([self._vec(t) for t in texts])

    def embed_query(self, text):
        return self._vec(text)

    def describe(self):
        return {"id": self.id}


def _toy_index() -> VectorIndex:
    texts = {"src/checkoutservice/main.go": "paymentservice client Charge shippingservice",
             "kubernetes-manifests/cartservice.yaml": "REDIS_ADDR redis-cart:6379 cartservice",
             "src/frontend/main.go": "frontend productcatalogservice currencyservice"}
    chunks = [c for rel, t in texts.items() for c in chunk_text(rel, t, "S2")]
    emb = FakeEmbedder()
    return VectorIndex(chunks, emb.embed_documents([c.text for c in chunks]),
                       {"embedder": emb.describe()})


# --- chunking ----------------------------------------------------------------------------

def test_chunks_cover_every_line_with_overlap():
    text = "\n".join(f"line {i}" for i in range(1, 151))
    chunks = chunk_text("a/b.go", text, "S2")
    assert [(c.start, c.end) for c in chunks][:2] == [(1, CHUNK_LINES),
                                                      (CHUNK_LINES - CHUNK_OVERLAP + 1,
                                                       2 * CHUNK_LINES - CHUNK_OVERLAP)]
    assert chunks[-1].end == 150
    covered = set()
    for c in chunks:
        covered |= set(range(c.start, c.end + 1))
        assert c.id == f"a/b.go:{c.start}-{c.end}"
        assert c.text.startswith(f"File: a/b.go (lines {c.start}-{c.end})\n")
    assert covered == set(range(1, 151))


def test_short_and_empty_files():
    assert chunk_text("x.yaml", "", "S1") == []
    (c,) = chunk_text("x.yaml", "a: 1\r\nb: 2\r\n\r\n", "S1")
    assert (c.start, c.end) == (1, 2) and "\r" not in c.text


# --- corpus = the KG's inputs --------------------------------------------------------------

@pytest.mark.parametrize("system", ["OB", "TT"])
def test_corpus_is_the_kg_input_set(system):
    if not SOURCES[system].is_dir():
        pytest.skip(f"source checkout {SOURCES[system]} not present")
    chunks, m = build_corpus(system, SOURCES[system])
    build = json.loads(CANDIDATES_JSON[system].read_text(encoding="utf-8"))
    paths = {f["path"] for f in m["files"]}
    assert set(build["input_sha256"]) <= paths
    fs = build["s2"]["files_scanned"]
    n_s2_kg = fs if isinstance(fs, int) else sum(fs.values())
    code = {p for p in paths if Path(p).suffix in {".go", ".py", ".cs", ".java", ".js"}}
    assert len(code) == n_s2_kg, "RAG code files differ from the files S2 scanned"
    assert m["by_source"]["S5"] == 1
    assert not any("s4" in p.lower() or p.endswith(".csv") for p in paths), "no traces in RAG"
    assert m["n_chunks"] == len(chunks)
    # no repository or organisation name in what the agent reads
    for c in chunks:
        assert "github.com/GoogleCloudPlatform" not in c.text.split("\n", 1)[0]
        assert not c.path.startswith(str(SOURCES[system]))


def test_corpus_refuses_a_different_checkout(tmp_path):
    with pytest.raises((ValueError, FileNotFoundError)):
        build_corpus("OB", tmp_path)


# --- index ------------------------------------------------------------------------------

def test_search_is_exact_and_deterministic():
    idx = _toy_index()
    q = FakeEmbedder().embed_query("paymentservice Charge")
    a, b = idx.search(q, 2), idx.search(q, 2)
    assert [c.id for c, _ in a] == [c.id for c, _ in b]
    assert a[0][0].path == "src/checkoutservice/main.go"
    assert a[0][1] >= a[1][1]


def test_index_round_trip_and_tamper_check(tmp_path, monkeypatch):
    import agent_v2.knowledge.rag.index as ix
    src = SOURCES["OB"]
    if not src.is_dir():
        pytest.skip("OB source checkout not present")
    monkeypatch.setattr(ix, "ROOT", tmp_path)  # versioned summary goes to tmp, not the repo
    built = build_index("OB", src, FakeEmbedder(), cache=tmp_path / "cache")
    loaded = load_index("OB", "fake", cache=tmp_path / "cache")
    assert [c.id for c in loaded.chunks] == [c.id for c in built.chunks]
    assert np.array_equal(loaded.vectors, built.vectors)
    summary = json.loads((tmp_path / "experiments/v2/rag/ob/index_fake.json").read_text())
    assert "files" not in summary["corpus"] and summary["corpus"]["files_sha256"]
    f = tmp_path / "cache/ob/fake/chunks.jsonl"
    f.write_text(f.read_text(encoding="utf-8") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        load_index("OB", "fake", cache=tmp_path / "cache")


# --- backend ----------------------------------------------------------------------------

def _rag(system="OB"):
    return RAGBackend(system, embedder=FakeEmbedder(), index=_toy_index(), k=2)


def test_same_tool_specs_as_kg():
    assert _rag().tool_specs() is TOOL_SPECS
    assert set(QUERIES) == set(TOOL_NAMES)


def test_results_are_chunks_with_refs():
    r = _rag().call("get_dependencies", {"service": "checkoutservice"})
    assert r.ok and len(r.lines) == len(r.refs) == 2
    assert all(line.startswith("File: ") for line in r.lines)
    assert set(r.refs) <= {c.id for c in _toy_index().chunks}


class _NoExec:
    def run(self, *a, **k):
        raise AssertionError("argument errors must not reach the executor")


@pytest.mark.parametrize("tool,args", [
    ("get_dependencies", {"service": "CheckoutService"}),
    ("get_dependencies", {"service": "checkout"}),
    ("get_dependencies", {}),
    ("get_dependencies", {"service": "checkoutservice", "x": 1}),
    ("get_paths", {"source": "frontend", "target": "redis", "max_hops": 9}),
    ("no_such_tool", {"service": "frontend"}),
])
def test_argument_errors_match_kg_backend(tool, args):
    rag = _rag().call(tool, args)
    kg = KGBackend("OB", executor=_NoExec()).call(tool, args)
    assert not rag.ok and not kg.ok
    assert rag.error == kg.error


def test_query_templates_name_no_system():
    kg = load_kg("OB")
    tokens = set(rename_tokens(kg, "OB")) | set(rename_tokens(load_kg("TT"), "TT"))
    for tool, tpl in QUERIES.items():
        text = tpl.lower()
        hit = [t for t in tokens if re.search(rf"(?<![a-z0-9]){re.escape(t.lower())}(?![a-z0-9])", text)]
        assert not hit, f"{tool} template names {hit}"
    q = build_query("get_paths", {"source": "frontend", "target": "redis"})
    assert "frontend" in q and "redis" in q


def test_embedder_must_match_index():
    class Other(FakeEmbedder):
        id = "other"
    with pytest.raises(ValueError, match="index built with"):
        RAGBackend("OB", embedder=Other(), index=_toy_index())


def test_factory_builds_rag():
    b = make_backend("rag", "RE2-OB", embedder=FakeEmbedder(), index=_toy_index())
    assert isinstance(b, RAGBackend) and b.context() == ""


def test_strip_license_removes_header_only():
    from agent_v2.knowledge.backends.rag import strip_license
    text = ("File: src/x/main.go (lines 1-9)\n// Copyright 2018 Google LLC\n//\n"
            "// Licensed under the Apache License, Version 2.0 (the \"License\");\n"
            "// you may not use this file except in compliance with the License.\n"
            "// You may obtain a copy of the License at\n//\n"
            "//      http://www.apache.org/licenses/LICENSE-2.0\n//\n"
            "// Unless required by applicable law or agreed to in writing, software\n"
            "// distributed under the License is distributed on an \"AS IS\" BASIS,\n"
            "// WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.\n"
            "// See the License for the specific language governing permissions and\n"
            "// limitations under the License.\n\npackage main\n// calls paymentservice\n")
    out = strip_license(text)
    assert out.splitlines()[0] == "File: src/x/main.go (lines 1-9)"
    assert "License" not in out and "Copyright" not in out
    assert out.splitlines()[1:] == ["package main", "// calls paymentservice"]
    plain = "File: a.yaml (lines 1-2)\nkind: Service\n"
    assert strip_license(plain) == plain
