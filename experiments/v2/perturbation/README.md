# Perturbation artifacts (spec 007 RDS-063/064, spec 008 RCE-025)

Neutral rename level only (spec 008 revision 2026-12-09). This folder holds the versioned
rename maps and the load reports of the renamed KG stacks; the renamed RAG index records live
in `experiments/v2/rag/neutral/<sys>/`.

| File | Content |
|---|---|
| `ob_neutral.json`, `tt_neutral.json` | rename maps (`agent_v2/perturbation/rename_map.py`) |
| `manifest.json` | sha256 of each map and of the KG export it was built from |
| `kg_load_ob.json`, `kg_load_tt.json` | load reports of the renamed KG stacks (counts, Cypher assertions, Memgraph dump leak scan) |
| `../rag/neutral/<sys>/index_qwen3-embedding-8b.json` | renamed RAG index records (embedder, chunk count, sha256 of chunks and vectors, source index sha256) |

A perturbed run needs three renamed artifacts besides the L0 entry (renamed on the fly by
the runner): the renamed KG in its own Memgraph stack (`kg` arms), the renamed RAG index
(`rag` arms) and the renamed candidates (built from the map). `kg_text` and `none` need
nothing else.

## Renamed KG stacks

The renamed KG keeps `system = RE2-OB` / `RE2-TT` (the backends key on it), so it must never
be loaded into the unperturbed stacks: a load clears the graph first.

| | Unperturbed | Renamed (neutral) |
|---|---|---|
| RE2-OB | Bolt 7689, Lab 3002, `infrastructure/memgraph-rcaeval-ob/` | **Bolt 7692**, Lab 3005, monitor 7449, `infrastructure/memgraph-rcaeval-ob-neutral/`, volume `memgraph-rcaeval-ob-neutral_memgraph_rcaeval_ob_neutral_data` |
| RE2-TT | Bolt 7691, Lab 3004, `infrastructure/memgraph-rcaeval-tt/` | **Bolt 7693**, Lab 3006, monitor 7450, `infrastructure/memgraph-rcaeval-tt-neutral/`, volume `memgraph-rcaeval-tt-neutral_memgraph_rcaeval_tt_neutral_data` |

Same image and flags as the other v2 stacks (snapshots on exit, recovery on startup, 1 GB).
Bring a stack up, load it, take it down:

    cd infrastructure/memgraph-rcaeval-ob-neutral
    docker compose up -d memgraph      # DB only; `docker compose up -d` adds the Lab UI
    docker port memgraph-rcaeval-ob-neutral 7687      # must print 7692 before any --execute
    cd ../..
    uv run python -I agent_v2/kg/cli.py load --profile config/v2/profiles/ob_upstream.yaml \
        --kg experiments/v2/kg/ob/kg.json --perturbation neutral \
        --bolt-uri bolt://localhost:7692 --execute \
        --report-out experiments/v2/perturbation/kg_load_ob.json
    (cd infrastructure/memgraph-rcaeval-ob-neutral && docker compose down)      # keeps the graph
    (cd infrastructure/memgraph-rcaeval-ob-neutral && docker compose down -v)   # wipes it

TT: the same with `memgraph-rcaeval-tt-neutral`, `config/v2/profiles/tt_v010.yaml`,
`experiments/v2/kg/tt/kg.json`, Bolt 7693 and `kg_load_tt.json`.

The perturbed loader (`agent_v2/kg/load.py`, `--perturbation neutral`) renames the KG export
with the versioned map (`Perturbation.load`: map sha256 against `manifest.json`, KG export
sha256 against the map) and:

- refuses Bolt 7687/7688 (frozen stacks), every port an unperturbed v2 profile declares
  (`config/v2/profiles/*.yaml`: 7689, 7691) and 7690 (reserved for RE2-SS);
- refuses to clear a target holding a node that is not v2 of the same system, or any node
  whose `name` is an original (unrenamed) name;
- after the load checks: node and edge counts equal the original export, the Cypher
  assertions K1, K2, K4, K5b, K6, K9 pass, K5 in its renamed form (label = camel(name),
  e.g. `:Svc04 {name: "svc-04"}`), and the leak gate's Memgraph dump (every node and edge
  property, `gate.Q_DUMP_NODES/Q_DUMP_EDGES`) has zero original rename tokens.

Result (2026-12-16): RE2-OB 27 nodes / 37 edges, RE2-TT 305 / 454, equal to the original
exports; every check passes, 0 leak hits over 41 (OB) and 166 (TT) rename tokens.

## Renamed RAG index

`apply.build_renamed_index` renames the chunks of the unperturbed index
(`experiments/v2/rag/cache/<sys>/qwen3-embedding-8b/`, sha256 checked against its manifest
by `load_index`) and embeds them again with the frozen embedder; the result goes to
`experiments/v2/rag/cache/neutral/<sys>/qwen3-embedding-8b/` (gitignored), where the runner
looks for it. Rebuild (needs `VLLM_BASE_URL`, environment or `.env`; the URL is never
recorded):

    uv run python - <<'PY'
    import shutil
    from pathlib import Path
    from agent_v2.knowledge.rag.embedders import OpenAICompatEmbedder, default_cache_dir
    from agent_v2.perturbation import apply as A
    from agent_v2.perturbation.rename_map import load_kg_export, load_map
    for s in ("OB", "TT"):
        A.build_renamed_index(s, load_map(s), load_kg_export(s), OpenAICompatEmbedder(batch=16))
        src = default_cache_dir() / "neutral" / s.lower() / "qwen3-embedding-8b" / "manifest.json"
        dst = Path(f"experiments/v2/rag/neutral/{s.lower()}/index_qwen3-embedding-8b.json")
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)
    PY

Since the cache is not versioned, a run in another checkout either rebuilds it or copies
`experiments/v2/rag/cache/neutral/` and checks the sha256 against the record here (the
runner's `load_index` refuses files that do not match their own manifest). The vectors come
from a remote vLLM endpoint: a rebuild whose sha256 differs is a different index.

Result (2026-12-16): RE2-OB 146 chunks (vectors sha256 `421bf2dd...`), RE2-TT 909 chunks
(`6f73b53f...`), 4096 dims, same chunk counts as the unperturbed indexes.

## Running a perturbed arm

    uv run python -m agent_v2.runner --arm A2 --model <model> --system OB --split dev \
        --perturbation neutral --perturbed-kg-uri bolt://localhost:7692 --run-id <id>
    uv run python -m agent_v2.runner --arm A4 --model <model> --system OB --split dev \
        --perturbation neutral --run-id <id>

The runner's preflight (`agent_v2/perturbation/gate.py`) scans every model-visible channel,
including a dump of the bound Memgraph stack and every RAG chunk, before the first LLM call.
Checked without an LLM on 2026-12-16: arms A1/A2 (kg on 7692) and A3/A4 (renamed index) on
three RE2-OB dev cases pass with 0 hits; the knowledge surface of the TT backends (kg on
7693, renamed index) passes; binding the kg backend to the unperturbed stack (7689) is caught
(318 hits in channel `knowledge`), and so is the unperturbed RAG index (OB 1039 hits, TT
3571). RE2-TT has no dev cases, so its per-case preflight runs only with the test split.
