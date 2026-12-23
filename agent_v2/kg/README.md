# agent_v2/kg: multi-source KG builder and validator (spec 007 M3)

Builds the knowledge graph of a system RCAEval ran, from five sources with
per-edge provenance, and validates it against an adjudicated reference.
v1 (`agent/kg_pipeline/`, Memgraph 7687) is frozen and is not imported.
Rules table: [`RULES.md`](RULES.md).

| Module | Content |
|---|---|
| `model.py` | Candidate / KgEdge / Evidence, profile loader with fail-fast validation, Bolt port guard (7687/7688 refused) |
| `sources/s1_config.py` | S1: k8s manifests, chart values, service config files (Spring YAML, nginx) |
| `sources/s2_code.py` | S2: tree-sitter AST (gRPC client stubs, REST client calls, drivers) |
| `sources/s3_contract.py` | S3: proto contracts, or REST routes (tree-sitter): Spring MVC controllers, Spring Data REST repositories, gorilla/mux routes |
| `sources/rest.py` | REST helpers: endpoint ids `"VERB /path"` (prefix routes `"VERB /p/**"`), URL evaluation on the AST (Java, Python), endpoint matching, route parsers |
| `sources/rest_js.py` | REST client calls in Node.js: `request(...)` and wrappers, URL evaluation across `require`d modules and `util.format` |
| `sources/s4_traces.py` | S4: normal-window trace topology, aggregated without case names |
| `sources/s5_curated.py` | S5: curated YAML with mandatory justification |
| `fusion.py` | rules R-CALL-M, R-DEP, R-USES, R-EXP, R-CUR (OWNS_DB dropped 2026-12-10); confidence |
| `build.py`, `cypher.py` | KG document (`kg.json`) and Cypher (`kg.cypher`) |
| `load.py` | guarded loader into the system's own Memgraph stack + Cypher assertions; `--perturbation neutral --bolt-uri` loads the renamed KG into its separate stack (7692 OB, 7693 TT; see `experiments/v2/perturbation/README.md`) |
| `validator/validate.py` | P/R/F1 per source, fused and fused without S4, at three levels; constraints; drift; without `--reference`, structural checks only (RE2-SS until its annotation exists) |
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
uv run python -I agent_v2/kg/cli.py build --profile $P \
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

## Pipeline (RE2-TT, static part)

Train Ticket v0.1.0 (`config/v2/profiles/tt_v010.yaml`, pin evidence in the
profile header). No S4: spec 008 keeps RE2-TT in the test split; open points in
[`RULES.md`](RULES.md) (RE2-TT section).

```bash
git clone --depth 1 --branch v0.1.0 https://github.com/FudanSELab/train-ticket tt-src   # 56b95d7
P=config/v2/profiles/tt_v010.yaml
uv run python -I agent_v2/kg/cli.py build --profile $P --source-root tt-src --no-s4 --out-dir experiments/v2/kg/tt
uv run python -I agent_v2/kg/cli.py validate --profile $P --kg-dir experiments/v2/kg/tt \
    --reference agent_v2/kg/validator/reference/tt.yaml --data-root <rcaeval>/data/RE2 \
    --out experiments/v2/kg_validation/tt          # no --observed-all: manual reference only
# Load: stack infrastructure/memgraph-rcaeval-tt (Bolt 7691, Lab 3004)
```

## Pipeline (RE2-SS, static part)

Sock Shop (`config/v2/profiles/ss_upstream.yaml`, pin evidence in the profile
header) is poly-repo: the deployment repository plus one repository per service,
each at the commit of the image tag its manifests deploy. No traces in RE2-SS, so
no S4; the reference is the author's blind annotation
(`validator/reference/ANNOTATION_GUIDE_SS.md`, `ss_human_TEMPLATE.yaml`), pending.
Refinements and open points: [`RULES.md`](RULES.md) (RE2-SS section).

```bash
# checkout root: microservices-demo/ (deployment) + one folder per service repository
mkdir ss-src && cd ss-src
git clone https://github.com/microservices-demo/microservices-demo
git -C microservices-demo checkout 9dff06fae4981921caec6a62393a6ebfce4b3e3f
for r in front-end:0.3.12 catalogue:0.3.5 user:0.4.7 payment:0.4.3 carts:0.4.8 \
         orders:0.4.7 shipping:0.4.8 queue-master:0.3.1; do
  git clone https://github.com/microservices-demo/${r%%:*} ${r%%:*} && git -C ${r%%:*} checkout ${r##*:}
done
cd -
P=config/v2/profiles/ss_upstream.yaml
uv run python -I agent_v2/kg/cli.py build --profile $P --source-root ss-src --no-s4 --out-dir experiments/v2/kg/ss
uv run python -m agent_v2.kg.audit.text_sweep --profile $P --source-root ss-src --profile-excludes \
    --out experiments/v2/kg_validation/ss_text_sweep.json
# Load into the RE2-SS stack (Bolt 7690, Lab 3003); dry run without --execute
(cd infrastructure/memgraph-rcaeval-ss && docker compose up -d)
uv run python -I agent_v2/kg/cli.py load --profile $P --kg experiments/v2/kg/ss/kg.json --execute \
    --assertions-out experiments/v2/kg/ss/memgraph_assertions.json
# Structural checks (no reference yet): constraints, deployment conformance, extractor logs,
# text-sweep recall bound; P/R/F1 once agent_v2/kg/validator/reference/ss_human.yaml exists
uv run python -I agent_v2/kg/cli.py validate --profile $P --kg-dir experiments/v2/kg/ss \
    --data-root <rcaeval>/full --text-sweep experiments/v2/kg_validation/ss_text_sweep.json \
    [--cypher-assertions experiments/v2/kg/ss/memgraph_assertions.json] \
    --out experiments/v2/kg_validation/ss_structural
```

The six S5 edges of `ss_upstream.curated.yaml` (calls of `orders` whose URI S2
cannot resolve) were approved by the author on 2026-12-23; `kg_document(..., exclude=["S5"])`
gives the KG without them (73 edges instead of 79). The SS KG export is registered in
`agent_v2/knowledge/interface.py` (`KG_EXPORTS["SS"]`), so L3 fallback mode on RE2-SS
uses the declared topology (`consistency.declared_edges_for("SS")`).

`--data-root` is read only for `pod-node-*.csv` (deployment conformance).

`build --from-candidates` regenerates `kg.json`/`kg.cypher` from the frozen
`candidates.json` without tree-sitter or the source checkout.

Tests: `uv run python -m unittest discover -s tests/v2` (tree-sitter tests
are skipped if tree-sitter-language-pack is not installed; it is a pinned project dependency).

## Graph schema (v2)

```
<ServiceName> -[:CALLS {method, rule, sources, pair_sources, confidence, flags, evidence}]-> <ServiceName>
<ServiceName> -[:DEPENDS_ON {...}]-> <ServiceName>
<ServiceName> -[:USES_DB {...}]-> :Database
<ServiceName> -[:EXPOSES {...}]-> :RpcMethod {name: "<Service>.<Method>", service, method}
```

For REST systems (RE2-TT, RE2-SS) `method` is the callee's endpoint, `"VERB /path/{var}"`
(`"VERB /prefix/**"` for a gorilla/mux PathPrefix route).

Constitution section 4 holds: no `:Service` label, label = PascalCase `name`,
one `CALLS` per method. Every node has `kg_version: "v2"` and `system`; the
loader refuses to clear a graph with any other node.
