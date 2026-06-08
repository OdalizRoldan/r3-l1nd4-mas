# legacy/

Pre-RAG experiments, kept for reference only. **Not used by the current pipeline**
and not covered by `pyproject.toml`/`uv.lock` — they predate the move to `uv`.

| File | What it was |
|---|---|
| `naive_agent.py` | First LangChain agent over raw `kubectl`-style context |
| `naive-agent2.py` | Iteration of the naive agent |
| `naive-rag.py` | First RAG pipeline sketch (superseded by `agent/rag_agent/` + `agent/rag_corpus/`) |
| `k8s_tools.py` | Kubernetes-integrated tool experiments |
| `test-llm.py` | LLM connectivity smoke test |
| `requirements.txt` | Dependency list for the above (the project now uses `uv` + `pyproject.toml`) |

The current, supported entry points live in `agent/`: `rag_corpus_builder.py`,
`rag_baseline_agent.py`, `rag_eval_runner.py`, and the `agent/kg_pipeline/` package.
