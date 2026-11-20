# MAS-KG version 2: OpenTelemetry portability milestone

Version 2 names the project milestone that extends the KG construction pipeline to a second system. It does not mean the MAS architecture has been redesigned or evaluated on that system. The preserved `v1.0-online-boutique` tag and frozen results remain the evidence for the earlier experiments; the existing benchmark called “v2” is a separate, historical Online Boutique experiment.

## Motivation and selection

The original profile abstraction had only been exercised on Online Boutique. OpenTelemetry Demo was selected to test the pipeline against another system that exposed protobuf definitions, Kubernetes dependency configuration and identifiable persistence. Train Ticket, Sock Shop and Bank of Anthos used REST; the evaluated DeathStarBench examples used Thrift or Consul. These were outside the existing input contract, not inferior research systems. See `specs/005-otel-demo-profile/plan.md` for the selection record.

OpenTelemetry Demo descends from Online Boutique and shares service names. This is a portability case study, not independent external validation or evidence of generalization to unrelated architectures. The port uses release 3.0.0, submodule commit `1755859a9de82c2e5e225be68abc401a5ebf2b4f`, and manifests rendered from Helm chart 0.41.0. The frozen manifest and its generation procedure are in `infrastructure/otel-demo-manifests/`.

## Changes required to make the pipeline work

The detailed finding-by-finding record and historical evidence are in `docs/kg/porte_otel_demo.md` and `specs/005-otel-demo-profile/tasks.md`. The port required ten generic changes across the profile loader and three pipeline phases:

1. Parse PostgreSQL DSNs and connection strings to resolve dependency hosts (H1).
2. Allow optional persistence blocks and guard the no-JSON path (H2); the no-Redis phase-3 case remains incomplete.
3. Allow services without listening ports (H3).
4. Add profile-defined source globs and warn when a language cannot be scanned (H8).
5. Record per-call HTTP or gRPC protocols instead of assuming gRPC (H10).
6. Introspect configured PostgreSQL schemas and qualify table names (H11). Install `psycopg2-binary` for the live PostgreSQL path (H12).
7. Parse dependency URLs as well as host-and-port values (H13).
8. Sanitize generated Cypher variable identifiers for schema-qualified tables (H14).
9. Split Cypher statements without breaking quoted semicolons (H15).
10. Apply specific environment-variable rules before generic suffix rules, recovering the Valkey dependency (H18).

The profile also records curated calls and protocols; the pipeline does not infer all relationships automatically. The graph uses a separate Memgraph instance and volume at Bolt port 7688. Phase 1 deletes the target graph: verify the active profile and destination before any `--execute` command.

## Recorded results and limitations

The feature's historical acceptance record reports 67 nodes and 77 edges, including 21 `CALLS` edges (16 gRPC and 5 HTTP), and four PostgreSQL tables introspected live. After calibration, automatic client scanning found 13 of 15 declared service pairs; manual curation and protocol correction preceded the final cross-check of 15 of 15 pairs. This is agreement between available sources, not independent runtime validation or a precision/recall estimate. The record also reports byte-identical Online Boutique outputs for all three phases and an unchanged 73-node/85-edge v1 graph. These are historical results, not a claim that the present PR reran live infrastructure.

Kafka edges are outside scope, leaving `FraudDetection` isolated. `FeatureFlagService` is unexpectedly included (H16), and a shared database node is named after its owner (H17). The phase-3 PostgreSQL-only case without Redis remains incomplete. See the detailed report before using the graph for conclusions.

## Reproduction and evaluation boundary

From the repository root, initialize the pinned submodules with `git submodule update --init --recursive` and install dependencies with `uv sync`. Start the separate stack from `infrastructure/memgraph-otel/` with `docker compose up -d`. After verifying `config/system_profile_otel.yaml` targets `bolt://localhost:7688`, run phases 1, 2 and 3 in order using `uv run python agent/kg_pipeline/phase1_proto_parser.py --profile config/system_profile_otel.yaml --execute` and the equivalent commands for `phase2_manifest_parser.py` and `phase3_db_schema_extractor.py`. Live schema introspection additionally requires the configured database and credentials; otherwise output may be inferred. Do not overwrite the frozen v1 graph.

The OTel corpus, incident set, MAS diagnosis and MAS-vs-RAG comparison have not been run. A new evaluation protocol and comparison conditions must be specified before those experiments; do not reuse v1 or benchmark-v2 claims as OTel results. Version 2 is a milestone label, not a release tag or a validated experimental result.
