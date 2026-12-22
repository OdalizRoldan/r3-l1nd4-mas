# RAG indexes (spec 007 RDS-041)

One record per system and embedder: `<sys>/index_<embedder>.json`. Each records the
embedder (model id, Ollama digest or the vLLM `/v1/models` entry; never the endpoint URL),
the chunker parameters, the corpus summary (files per source, sha256 of the file list) and
the sha256 of the chunk and vector files.

The chunks and vectors themselves live in `cache/` (not versioned) and are rebuilt from the
pinned source checkout:

    uv run python -m agent_v2.knowledge.rag.index --system OB \
        --source-root <checkout of microservices-demo v0.9.0> --embedder nomic-embed-text
    uv run python -m agent_v2.knowledge.rag.index --system TT \
        --source-root <checkout of train-ticket v0.1.0> --embedder qwen3-embedding-8b

`qwen3-embedding-8b` needs `VLLM_BASE_URL` in the environment or `.env`. A rebuilt index
whose sha256 differs from the record here is a different index: Ollama and vLLM versions can
change the vectors. `load_index` refuses cache files that do not match their own manifest.

RDS-044 (code-aware hybrid RAG): `<sys>/bm25.json` and `neutral/<sys>/bm25.json` pin
the BM25 index the backend rebuilds in memory from the sha-checked `chunks.jsonl`
(tokenizer version, k1, b, vocabulary and document-frequency sha256, RRF constant,
expansion rule). Regenerate with `uv run python -m agent_v2.knowledge.rag.lexical`. The
variant retrieval check writes `retrieval_eval_rds044.{json,md}`
(`retrieval_eval --variants ...`); it needs the 37 query vectors once from the endpoint
and caches them in `cache/queries/`. `retrieval_eval_rds044_lexical.{json,md}` holds the
lexical-only diagnostics, which need no embeddings.

The corpus is the set of files the KG is built from (S1, S2, S3, S5), checked by sha256
against `experiments/v2/kg/<sys>/candidates.json`. The observed traces (S4) are not in it;
compare RAG with the KG without S4 (RCE-009).
