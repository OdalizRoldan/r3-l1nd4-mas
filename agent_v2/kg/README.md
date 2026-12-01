# agent_v2/kg: multi-source KG builder and validator (spec 007 M3)

Builds the knowledge graph of a system RCAEval ran, from five sources with
per-edge provenance, and validates it against an adjudicated reference.
v1 (`agent/kg_pipeline/`, Memgraph 7687) is frozen and is not imported.
Rules table: [`RULES.md`](RULES.md).

| Module | Content |
|---|---|
| `model.py` | Candidate / KgEdge / Evidence, profile loader with fail-fast validation, Bolt port guard (7687/7688 refused) |
| `sources/s1_config.py` | S1: k8s manifests and chart values |
| `sources/s2_code.py` | S2: tree-sitter AST (client stubs, drivers, DDL) |
| `sources/s3_contract.py` | S3: proto contracts (tree-sitter) |
| `sources/s4_traces.py` | S4: normal-window trace topology, aggregated without case names |
| `sources/s5_curated.py` | S5: curated YAML with mandatory justification |
| `fusion.py` | rules R-CALL-M, R-DEP, R-USES, R-OWNS, R-EXP, R-CUR; confidence |
| `build.py`, `cypher.py` | KG document (`kg.json`) and Cypher (`kg.cypher`) |
| `load.py` | guarded loader into the system's own Memgraph stack + Cypher assertions |
| `validator/validate.py` | P/R/F1 per source, fused and fused without S4, at three levels; constraints; drift |
| `validator/constraints.py` | K1-K10 checks (Python and Cypher) |
| `validator/reference/<system>.yaml` | manual reference annotation + adjudication log |

## Pipeline (RE2-OB)

Inputs outside the repo: the RCAEval data (`data/rcaeval/full/`, untrusted)
and a checkout of the pinned upstream commit (profile `source.commit`):

```bash
git clone https://github.com/GoogleCloudPlatform/microservices-demo ob-src
git -C ob-src checkout d138db567079e2ef982d46b2993f8349cb18e2b2   # v0.9.0
```

All commands from the repository root, with an isolated interpreter:

```bash
P=config/v2/profiles/ob_upstream.yaml
D=<repo>/data/rcaeval/full
# 1. S4 (dev split = KG source; all cases = trace part of the reference)
uv run python -I agent_v2/kg/cli.py s4 --profile $P --data-root $D --split dev --out experiments/v2/kg/ob/s4_observed_dev.json
uv run python -I agent_v2/kg/cli.py s4 --profile $P --data-root $D --split all --out experiments/v2/kg/ob/s4_observed_all.json
# 2. S1-S5 + fusion (tree-sitter is optional for the rest, so it is not a project dependency)
uv run --with tree-sitter-language-pack python -I agent_v2/kg/cli.py build --profile $P \
    --source-root ob-src --s4 experiments/v2/kg/ob/s4_observed_dev.json --out-dir experiments/v2/kg/ob
# 3. Load into the RE2-OB stack (Bolt 7689); dry run without --execute
(cd infrastructure/memgraph-rcaeval-ob && docker compose up -d)
uv run python -I agent_v2/kg/cli.py load --profile $P --kg experiments/v2/kg/ob/kg.json --execute \
    --assertions-out experiments/v2/kg/ob/memgraph_assertions.json
# 4. Validate
uv run python -I agent_v2/kg/cli.py validate --profile $P --kg-dir experiments/v2/kg/ob \
    --reference agent_v2/kg/validator/reference/ob.yaml --observed-all experiments/v2/kg/ob/s4_observed_all.json \
    --data-root $D --cypher-assertions experiments/v2/kg/ob/memgraph_assertions.json --out experiments/v2/kg_validation/ob
```

`build --from-candidates` regenerates `kg.json`/`kg.cypher` from the frozen
`candidates.json` without tree-sitter or the source checkout.

Tests: `uv run python -m unittest discover -s tests/v2` (tree-sitter tests
are skipped unless run with `uv run --with tree-sitter-language-pack`).

## Graph schema (v2)

```
<ServiceName> -[:CALLS {method, rule, sources, pair_sources, confidence, flags, evidence}]-> <ServiceName>
<ServiceName> -[:DEPENDS_ON {...}]-> <ServiceName>
<ServiceName> -[:USES_DB | :OWNS_DB {...}]-> :Database
<ServiceName> -[:EXPOSES {...}]-> :RpcMethod {name: "<Service>.<Method>", service, method}
```

Constitution section 4 holds: no `:Service` label, label = PascalCase `name`,
one `CALLS` per method. Every node has `kg_version: "v2"` and `system`; the
loader refuses to clear a graph with any other node.
