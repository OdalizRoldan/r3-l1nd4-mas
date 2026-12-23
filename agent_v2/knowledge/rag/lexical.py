"""Code-aware lexical retrieval for the ``rag`` backend (spec 007 RDS-044, R1 and R4).

Approved by the author on 2026-12-22, before the preregistration freeze. Everything here is
deterministic, local and LLM-free; all constants are fixed in advance and not tuned on any
test or retrieval-check result.

R1: hybrid retrieval
--------------------
A BM25 index over the SAME chunks as the dense index (``chunks.jsonl``, full chunk text
including its ``File:`` header line), with an identifier-aware tokenizer:

1. raw tokens are maximal runs of ``[A-Za-z0-9_.-]``; every other character (spaces,
   ``/``, ``:``, quotes, brackets, operators) separates tokens. Leading and trailing
   ``.``, ``-`` and ``_`` are stripped;
2. for each raw token occurrence the emitted terms are the distinct members of: the whole
   token lowercased, each segment between ``-``, ``_`` and ``.`` lowercased, and each
   camelCase part of each segment lowercased (``CartServiceClient`` -> ``cart``,
   ``service``, ``client``; acronym runs as in ``HTTPServer`` -> ``http``, ``server``);
3. terms shorter than 2 characters are dropped. No stop words, no stemming.

``ts-order-service:12031`` therefore yields ``ts-order-service``, ``ts``, ``order``,
``service`` and ``12031``; ``CART_SERVICE_ADDR`` yields ``cart_service_addr``, ``cart``,
``service``, ``addr``.

Scoring is Okapi BM25 with ``k1 = 1.2`` and ``b = 0.75`` and the non-negative idf
``ln(1 + (N - df + 0.5) / (df + 0.5))``. Query terms are deduplicated (each distinct term
counts once). Ties are broken by chunk order. Only chunks with a positive BM25 score are in
the lexical ranking.

The dense ranking (exact cosine over every chunk) and the lexical ranking are fused by
reciprocal rank fusion (Cormack et al., SIGIR 2009) with the constant ``RRF_K = 60``:
``score(d) = sum_r 1 / (60 + rank_r(d))`` over the rankings ``d`` appears in, ranks
1-based, no depth cut-off. Ties are broken by chunk order. The top ``k`` (5) are returned.

R4: deterministic query expansion
---------------------------------
Each entity name passed to a tool is expanded into its identifier variants by one rule
(``name_variants``), with no LLM and no knowledge from the KG (no edges, no resolved hosts,
no other entity):

- words: split the canonical name on ``-``, ``_``, ``.`` and camelCase boundaries,
  lowercase; then, if the last word ends in ``service`` and is longer than it, split that
  suffix off (``cartservice`` -> ``cart``, ``service``);
- variants, in this order, duplicates removed: the canonical name; the words joined with
  nothing, ``-`` and ``_``; PascalCase; camelCase; UPPER_SNAKE; and UPPER_SNAKE followed by
  each environment suffix ``_ADDR``, ``_HOST``, ``_PORT``.

``cartservice`` -> ``cartservice cart-service cart_service CartService cartService
CART_SERVICE CART_SERVICE_ADDR CART_SERVICE_HOST CART_SERVICE_PORT``.

The variants are appended to the lexical (BM25) query only. The dense query is the
unchanged template text, so the query embedding is the same in every variant and the
expansion acts through the lexical channel alone. Under the neutral rename the rule runs
on the renamed names (``svc-03`` -> ``svc03``, ``Svc03``, ``SVC_03_ADDR``, ...), and the
leak gate scans the expansion of every entity and the BM25 vocabulary
(``agent_v2/perturbation/gate.py``, ``knowledge_surface``).
"""
from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass, field
from typing import Iterable, Sequence

TOKENIZER_VERSION = "ident-v1"
BM25_K1 = 1.2
BM25_B = 0.75
RRF_K = 60
MIN_TERM_LEN = 2
SERVICE_SUFFIX = "service"
ENV_SUFFIXES = ("_ADDR", "_HOST", "_PORT")

_RAW = re.compile(r"[A-Za-z0-9_.\-]+")
_SEG = re.compile(r"[-_.]+")
# Same camel splitter as the rename map (agent_v2/perturbation/rename_map.py).
_CAMEL_PARTS = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+|\d+")


def _token_terms(raw: str) -> list[str]:
    tok = raw.strip("._-")
    if not tok:
        return []
    out = [tok.lower()]
    for seg in _SEG.split(tok):
        if not seg:
            continue
        out.append(seg.lower())
        out.extend(p.lower() for p in _CAMEL_PARTS.findall(seg))
    seen, terms = set(), []
    for t in out:
        if len(t) >= MIN_TERM_LEN and t not in seen:
            seen.add(t)
            terms.append(t)
    return terms


def tokenize(text: str) -> list[str]:
    """Identifier-aware terms of ``text``, in order (one group per raw token occurrence)."""
    out: list[str] = []
    for m in _RAW.finditer(text):
        out.extend(_token_terms(m.group(0)))
    return out


def name_words(name: str) -> list[str]:
    words: list[str] = []
    for seg in _SEG.split(name):
        words.extend(p.lower() for p in _CAMEL_PARTS.findall(seg))
    if words and words[-1].endswith(SERVICE_SUFFIX) and len(words[-1]) > len(SERVICE_SUFFIX):
        words[-1:] = [words[-1][:-len(SERVICE_SUFFIX)], SERVICE_SUFFIX]
    return words


def name_variants(name: str) -> list[str]:
    """The R4 identifier variants of one entity name (rule in the module docstring)."""
    w = name_words(name)
    if not w:
        return [name]
    upper = "_".join(x.upper() for x in w)
    cand = [name, "".join(w), "-".join(w), "_".join(w),
            "".join(x[:1].upper() + x[1:] for x in w),
            w[0] + "".join(x[:1].upper() + x[1:] for x in w[1:]),
            upper, *(upper + s for s in ENV_SUFFIXES)]
    seen, out = set(), []
    for v in cand:
        if v not in seen:
            seen.add(v)
            out.append(v)
    return out


def expand_query(text: str, names: Iterable[str]) -> str:
    """Lexical query: the template text followed by the variants of each entity name."""
    extra = [v for n in names for v in name_variants(n)]
    return text + ("\n" + " ".join(extra) if extra else "")


@dataclass
class BM25Index:
    """Okapi BM25 over a fixed list of documents (chunk texts, in index order)."""
    doc_terms: list[Counter]
    doc_len: list[int]
    df: dict[str, int]
    avgdl: float
    k1: float = BM25_K1
    b: float = BM25_B
    _idf: dict[str, float] = field(default_factory=dict, repr=False)

    @classmethod
    def build(cls, texts: Sequence[str], k1: float = BM25_K1, b: float = BM25_B) -> "BM25Index":
        terms = [Counter(tokenize(t)) for t in texts]
        lens = [sum(c.values()) for c in terms]
        df: Counter = Counter()
        for c in terms:
            df.update(c.keys())
        avgdl = (sum(lens) / len(lens)) if lens else 0.0
        return cls(terms, lens, dict(df), avgdl, k1, b)

    @property
    def n(self) -> int:
        return len(self.doc_terms)

    def idf(self, term: str) -> float:
        if term not in self._idf:
            d = self.df.get(term, 0)
            self._idf[term] = math.log(1.0 + (self.n - d + 0.5) / (d + 0.5))
        return self._idf[term]

    def scores(self, query: str) -> list[float]:
        q = sorted(set(tokenize(query)))          # distinct terms, fixed summation order
        out = [0.0] * self.n
        for t in q:
            if t not in self.df:
                continue
            idf = self.idf(t)
            for i, c in enumerate(self.doc_terms):
                f = c.get(t)
                if f:
                    norm = self.k1 * (1 - self.b + self.b * self.doc_len[i] / self.avgdl)
                    out[i] += idf * f * (self.k1 + 1) / (f + norm)
        return out

    def ranking(self, query: str) -> list[int]:
        """Doc indices with a positive score, best first; ties by doc order."""
        s = self.scores(query)
        return sorted((i for i in range(self.n) if s[i] > 0), key=lambda i: (-s[i], i))

    def vocabulary(self) -> list[str]:
        return sorted(self.df)

    def describe(self) -> dict:
        vocab = self.vocabulary()
        return {"tokenizer": TOKENIZER_VERSION, "k1": self.k1, "b": self.b,
                "idf": "ln(1 + (N - df + 0.5) / (df + 0.5))", "min_term_len": MIN_TERM_LEN,
                "n_docs": self.n, "avgdl": round(self.avgdl, 4), "vocab_size": len(vocab),
                "vocab_sha256": hashlib.sha256("\n".join(vocab).encode("utf-8")).hexdigest(),
                "df_sha256": hashlib.sha256(
                    json.dumps(self.df, sort_keys=True).encode("utf-8")).hexdigest()}


def rrf(rankings: Sequence[Sequence[int]], k: int = RRF_K) -> list[int]:
    """Reciprocal rank fusion of rankings of doc indices; ties by doc index."""
    score: dict[int, float] = {}
    for r in rankings:
        for rank, i in enumerate(r, 1):
            score[i] = score.get(i, 0.0) + 1.0 / (k + rank)
    return sorted(score, key=lambda i: (-score[i], i))


def write_records(embedder_id: str = "qwen3-embedding-8b", levels: Sequence[str] = ("", "neutral"),
                  systems: Sequence[str] = ("OB", "TT")) -> list[str]:
    """Versioned BM25 records, next to the index records: ``experiments/v2/rag/[neutral/]
    <sys>/bm25.json``. The BM25 index is rebuilt in memory from the sha-checked
    ``chunks.jsonl`` each time a backend loads; the record pins what that rebuild must give."""
    from agent_v2.knowledge.interface import ROOT
    from agent_v2.knowledge.rag.embedders import default_cache_dir
    from agent_v2.knowledge.rag.index import index_dir, load_index
    written = []
    for level in levels:
        cache = default_cache_dir() / level if level else default_cache_dir()
        for s in systems:
            if not (index_dir(s, embedder_id, cache) / "manifest.json").is_file():
                continue
            idx = load_index(s, embedder_id, cache)
            rec = {"system": s, "level": level or "original", "source_index": embedder_id,
                   "chunks_sha256": idx.manifest["chunks_sha256"],
                   "bm25": BM25Index.build([c.text for c in idx.chunks]).describe(),
                   "rrf_k": RRF_K,
                   "expansion": {"service_suffix": SERVICE_SUFFIX, "env_suffixes": list(ENV_SUFFIXES)}}
            out = ROOT / "experiments/v2/rag" / level / s.lower() / "bm25.json"
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(json.dumps(rec, indent=1) + "\n", encoding="utf-8")
            written.append(out.relative_to(ROOT).as_posix())
    return written


if __name__ == "__main__":
    for path in write_records():
        print(path)
