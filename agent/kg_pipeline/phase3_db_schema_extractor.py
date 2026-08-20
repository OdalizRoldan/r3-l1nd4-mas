"""
Phase 1 - Step 3: Database Schema Extractor
===========================================
Extracts or infers the schema of each heterogeneous database in the cluster:

  1. PostgreSQL (CheckoutService / postgres-checkout):
       - Attempts live connection and information_schema query.
       - Falls back to DDL inference from PlaceOrder business logic in main.go.
       - Certainty flag: "live" vs "inferred".

  2. Redis (CartService / redis-cart):
       - Attempts live connection and SCAN keyspace inspection.
       - Falls back to static analysis of RedisCartStore.cs + proto Cart type.
       - Key pattern: <userId> → protobuf-serialised Cart{userId, items[]{productId, quantity}}

  3. JSON (ProductCatalogService / products.json):
       - Always available statically; reads and recursively infers schema.
       - Certainty flag: always "static".

Output: Cypher enrichment that adds schema nodes to existing Database nodes:
  - SchemaTable  -[:HAS_TABLE]->   Database   (PostgreSQL)
  - SchemaColumn -[:HAS_COLUMN]->  SchemaTable
  - RedisKeyPattern -[:HAS_SCHEMA]-> Database  (Redis)
  - SchemaField  -[:HAS_FIELD]->   Database   (JSON, hierarchical)

Usage:
    python phase3_db_schema_extractor.py
    python phase3_db_schema_extractor.py --output json
    python phase3_db_schema_extractor.py --execute          # push to Memgraph
    python phase3_db_schema_extractor.py --pg-host localhost --pg-port 5432
    python phase3_db_schema_extractor.py --redis-host localhost --redis-port 6379
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
# REPO_ROOT es la raiz de ESTE repositorio (no del sistema bajo estudio); solo
# se usa para relativizar rutas en la salida. Todo lo especifico del sistema
# (rutas, DDL curado, key pattern) viene del system profile (spec 003).
REPO_ROOT = Path(__file__).parent.parent.parent

try:
    from .system_profile import SystemProfile, load_profile
except ImportError:  # ejecucion standalone (sys.path[0] = kg_pipeline/)
    from system_profile import SystemProfile, load_profile

# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class SchemaColumn:
    name: str
    data_type: str
    nullable: bool = True
    is_primary_key: bool = False
    is_foreign_key: bool = False
    references: str | None = None   # "<table>.<column>"
    note: str = ""


@dataclass
class SchemaTable:
    name: str
    columns: list[SchemaColumn] = field(default_factory=list)


@dataclass
class PostgresSchema:
    database: str          # "checkout_transactions"
    certainty: str         # "live" | "inferred"
    tables: list[SchemaTable] = field(default_factory=list)


@dataclass
class RedisKeyPattern:
    pattern: str           # e.g. "<user_id>"
    key_type: str          # "string" (raw bytes / protobuf)
    value_encoding: str    # "protobuf"
    value_proto_type: str  # e.g. "hipstershop.Cart"
    value_fields: list[dict] = field(default_factory=list)
    certainty: str = "inferred"
    ttl: str = "none"


@dataclass
class JsonSchemaField:
    name: str
    json_type: str          # "string" | "integer" | "number" | "boolean" | "array" | "object" | "null"
    nullable: bool = False
    children: list["JsonSchemaField"] = field(default_factory=list)
    array_item_type: str | None = None   # type of array items if json_type == "array"


@dataclass
class JsonSchema:
    source_file: str
    root_type: str          # always "object"
    fields: list[JsonSchemaField] = field(default_factory=list)
    record_count: int = 0


# ---------------------------------------------------------------------------
# 1. PostgreSQL extractor
# ---------------------------------------------------------------------------

# El DDL curado (antes INFERRED_PG_TABLES hardcodeado aqui) vive ahora en el
# perfil (persistence.postgres.inferred_tables) y se materializa con esto:

def tables_from_profile(prof: SystemProfile) -> list[SchemaTable]:
    """Materializa persistence.postgres.inferred_tables como SchemaTable/Column."""
    tables = []
    for t in prof.pg_tables:
        columns = [
            SchemaColumn(
                name=c["name"],
                data_type=str(c["data_type"]),
                nullable=c.get("nullable", True),
                is_primary_key=c.get("is_primary_key", False),
                is_foreign_key=c.get("is_foreign_key", False),
                references=c.get("references"),
                note=c.get("note", ""),
            )
            for c in t["columns"]
        ]
        tables.append(SchemaTable(name=t["name"], columns=columns))
    return tables


def redis_pattern_from_profile(prof: SystemProfile) -> RedisKeyPattern | None:
    """Materializa persistence.redis.key_pattern (antes INFERRED_REDIS_KEY_PATTERN)."""
    kp = prof.redis_key_pattern
    if not kp:
        return None
    return RedisKeyPattern(
        pattern=kp["pattern"],
        key_type=kp["key_type"],
        value_encoding=kp["value_encoding"],
        value_proto_type=kp["value_proto_type"],
        value_fields=list(kp.get("value_fields", [])),
        certainty=kp.get("certainty", "inferred"),
        ttl=str(kp.get("ttl", "none")),
    )


def extract_postgres_schema(host: str, port: int, dbname: str,
                            user: str, password: str,
                            fallback_tables: list[SchemaTable],
                            schemas: list[str] | None = None) -> PostgresSchema:
    """
    Try a live connection to PostgreSQL and query information_schema.
    Falls back gracefully to the inferred DDL if connection fails or DB is empty.

    `schemas` acota los espacios de nombres a introspeccionar. Antes estaba fijado
    a 'public'; un sistema que particiona por servicio en esquemas propios
    devolvia cero tablas y caia en silencio al modo inferido (spec 005 H11).
    """
    schemas = list(schemas or ["public"])
    try:
        import psycopg2  # type: ignore
        conn = psycopg2.connect(
            host=host, port=port, dbname=dbname, user=user, password=password,
            connect_timeout=3
        )
        cur = conn.cursor()

        # Fetch tables
        cur.execute("""
            SELECT table_schema, table_name
            FROM information_schema.tables
            WHERE table_schema = ANY(%s)
            ORDER BY table_schema, table_name;
        """, (schemas,))
        table_rows = cur.fetchall()

        if not table_rows:
            print(f"  [PG] Connected to '{dbname}' but no tables found — using inferred DDL.", file=sys.stderr)
            conn.close()
            return PostgresSchema(
                database=dbname,
                certainty="inferred",
                tables=fallback_tables
            )

        tables = []
        for (table_schema, table_name) in table_rows:
            cur.execute("""
                SELECT
                    c.column_name,
                    c.data_type,
                    c.is_nullable,
                    CASE WHEN pk.column_name IS NOT NULL THEN true ELSE false END AS is_pk,
                    CASE WHEN fk.column_name IS NOT NULL THEN true ELSE false END AS is_fk,
                    fk.foreign_table_name || '.' || fk.foreign_column_name AS fk_ref
                FROM information_schema.columns c
                LEFT JOIN (
                    SELECT kcu.column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                        ON tc.constraint_name = kcu.constraint_name
                    WHERE tc.table_name = %s AND tc.table_schema = %s
                      AND tc.constraint_type = 'PRIMARY KEY'
                ) pk ON c.column_name = pk.column_name
                LEFT JOIN (
                    SELECT kcu.column_name,
                           ccu.table_name  AS foreign_table_name,
                           ccu.column_name AS foreign_column_name
                    FROM information_schema.table_constraints tc
                    JOIN information_schema.key_column_usage kcu
                        ON tc.constraint_name = kcu.constraint_name
                    JOIN information_schema.constraint_column_usage ccu
                        ON tc.constraint_name = ccu.constraint_name
                    WHERE tc.table_name = %s AND tc.table_schema = %s
                      AND tc.constraint_type = 'FOREIGN KEY'
                ) fk ON c.column_name = fk.column_name
                WHERE c.table_name = %s AND c.table_schema = %s
                ORDER BY c.ordinal_position;
            """, (table_name, table_schema, table_name, table_schema,
                  table_name, table_schema))

            columns = []
            for row in cur.fetchall():
                col_name, data_type, is_nullable, is_pk, is_fk, fk_ref = row
                columns.append(SchemaColumn(
                    name=col_name,
                    data_type=data_type.upper(),
                    nullable=(is_nullable == "YES"),
                    is_primary_key=bool(is_pk),
                    is_foreign_key=bool(is_fk),
                    references=fk_ref,
                ))
            qualified = (f"{table_schema}.{table_name}" if len(schemas) > 1
                         else table_name)
            tables.append(SchemaTable(name=qualified, columns=columns))

        conn.close()
        print(f"  [PG] Live schema extracted: {len(tables)} table(s).", file=sys.stderr)
        return PostgresSchema(database=dbname, certainty="live", tables=tables)

    except Exception as exc:
        print(f"  [PG] Could not connect ({exc}) — using inferred DDL.", file=sys.stderr)
        return PostgresSchema(
            database=dbname,
            certainty="inferred",
            tables=fallback_tables
        )


# ---------------------------------------------------------------------------
# 2. Redis extractor
# ---------------------------------------------------------------------------
# El key pattern curado vive en el perfil (persistence.redis.key_pattern; la
# evidencia de curacion — RedisCartStore.cs — se cita alli).


def extract_redis_schema(host: str, port: int) -> tuple[dict, str]:
    """
    Try a live connection to Redis, SCAN keyspace, detect key patterns and TTLs.
    Returns (key_stats_dict, certainty).
    """
    try:
        import redis as redis_lib  # type: ignore
        r = redis_lib.Redis(host=host, port=port, socket_connect_timeout=3, decode_responses=False)
        r.ping()

        # SCAN a sample of keys (up to 100)
        sample_keys = []
        cursor = 0
        while True:
            cursor, keys = r.scan(cursor, count=50)
            sample_keys.extend(keys)
            if cursor == 0 or len(sample_keys) >= 100:
                break

        total_keys = r.dbsize()
        key_types: dict[str, int] = {}
        ttl_distribution: dict[str, int] = {"no_ttl": 0, "with_ttl": 0}

        for k in sample_keys[:100]:
            ktype = r.type(k).decode()
            key_types[ktype] = key_types.get(ktype, 0) + 1
            ttl_val = r.ttl(k)
            if ttl_val == -1:
                ttl_distribution["no_ttl"] += 1
            else:
                ttl_distribution["with_ttl"] += 1

        stats = {
            "total_keys": total_keys,
            "sampled": len(sample_keys),
            "key_types": key_types,
            "ttl_distribution": ttl_distribution,
        }
        print(f"  [Redis] Live keyspace: {total_keys} keys, types={key_types}", file=sys.stderr)
        return stats, "live"

    except Exception as exc:
        print(f"  [Redis] Could not connect ({exc}) — using inferred key pattern.", file=sys.stderr)
        return {}, "inferred"


# ---------------------------------------------------------------------------
# 3. JSON schema extractor
# ---------------------------------------------------------------------------

def _python_type_to_json_type(value: Any) -> str:
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    if value is None:
        return "null"
    return "unknown"


def _infer_fields(obj: dict, sample_count: int = 1) -> list[JsonSchemaField]:
    """Recursively infer JsonSchemaField list from a sample dict."""
    fields = []
    for key, value in obj.items():
        json_type = _python_type_to_json_type(value)
        sf = JsonSchemaField(name=key, json_type=json_type)

        if json_type == "object" and isinstance(value, dict):
            sf.children = _infer_fields(value)

        elif json_type == "array" and isinstance(value, list) and value:
            first_item = value[0]
            item_type = _python_type_to_json_type(first_item)
            sf.array_item_type = item_type
            if item_type == "object" and isinstance(first_item, dict):
                # Merge all items to detect optional fields
                merged: dict[str, Any] = {}
                optional_keys: set[str] = set()
                for item in value:
                    if isinstance(item, dict):
                        for k, v in item.items():
                            if k not in merged:
                                merged[k] = v
                            # Mark as optional if not present in all records
                for item in value:
                    if isinstance(item, dict):
                        for k in merged:
                            if k not in item:
                                optional_keys.add(k)
                child_fields = _infer_fields(merged)
                for cf in child_fields:
                    cf.nullable = cf.name in optional_keys
                sf.children = child_fields

        fields.append(sf)
    return fields


def extract_json_schema(json_path: Path) -> JsonSchema:
    """Parse products.json and infer a typed schema from all records."""
    raw = json.loads(json_path.read_text(encoding="utf-8"))

    # Top level: {"products": [...]}
    root_fields = []
    record_count = 0

    for key, value in raw.items():
        json_type = _python_type_to_json_type(value)
        sf = JsonSchemaField(name=key, json_type=json_type)

        if json_type == "array" and isinstance(value, list) and value:
            record_count = len(value)
            first = value[0]
            item_type = _python_type_to_json_type(first)
            sf.array_item_type = item_type

            if item_type == "object":
                # Merge ALL records to find optional fields
                merged: dict[str, Any] = {}
                optional_keys: set[str] = set()
                for rec in value:
                    if isinstance(rec, dict):
                        for k, v in rec.items():
                            if k not in merged:
                                merged[k] = v
                for rec in value:
                    if isinstance(rec, dict):
                        for k in merged:
                            if k not in rec:
                                optional_keys.add(k)
                child_fields = _infer_fields(merged)
                for cf in child_fields:
                    cf.nullable = cf.name in optional_keys
                sf.children = child_fields

        root_fields.append(sf)

    return JsonSchema(
        source_file=str(json_path.relative_to(REPO_ROOT)),
        root_type="object",
        fields=root_fields,
        record_count=record_count,
    )


# ---------------------------------------------------------------------------
# Cypher generation
# ---------------------------------------------------------------------------

def _esc(s: str) -> str:
    """Escape double quotes for Cypher string literals."""
    return s.replace('"', '\\"')


def _col_cypher_props(col: SchemaColumn) -> str:
    parts = [
        f'name: "{_esc(col.name)}"',
        f'data_type: "{_esc(col.data_type)}"',
        f'nullable: {str(col.nullable).lower()}',
        f'is_primary_key: {str(col.is_primary_key).lower()}',
        f'is_foreign_key: {str(col.is_foreign_key).lower()}',
    ]
    if col.references:
        parts.append(f'references: "{_esc(col.references)}"')
    if col.note:
        parts.append(f'note: "{_esc(col.note)}"')
    return ", ".join(parts)


def _json_field_cypher(field: JsonSchemaField, parent_name: str | None,
                        parent_is_db: bool, lines: list[str], counter: list[int]):
    """
    Recursively emit self-contained MERGE/MATCH statements for a JsonSchemaField.
    Each statement is independent — no variables are shared across statements.

    parent_name: name property of the parent SchemaField (None if parent is Database)
    parent_is_db: True if the parent node is :Database{engine:"JSON"}
    """
    counter[0] += 1
    nullable_str = str(field.nullable).lower()

    children_types = ""
    if field.children:
        child_names = [c.name for c in field.children]
        children_types = f', child_fields: {json.dumps(child_names)}'

    array_item = ""
    if field.array_item_type:
        array_item = f', array_item_type: "{field.array_item_type}"'

    # MERGE the field node
    lines.append(
        f'MERGE (:SchemaField {{name: "{_esc(field.name)}", '
        f'json_type: "{field.json_type}", nullable: {nullable_str}'
        f'{array_item}{children_types}}});'
    )

    # MATCH parent + this field, MERGE the relationship
    if parent_is_db:
        lines.append(
            f'MATCH (pdb:Database {{engine: "JSON"}}), '
            f'(cf:SchemaField {{name: "{_esc(field.name)}"}}) '
            f'MERGE (pdb)-[:HAS_FIELD]->(cf);'
        )
    else:
        lines.append(
            f'MATCH (pf:SchemaField {{name: "{_esc(parent_name)}"}}), '
            f'(cf:SchemaField {{name: "{_esc(field.name)}"}}) '
            f'MERGE (pf)-[:HAS_FIELD]->(cf);'
        )

    for child in field.children:
        _json_field_cypher(child, field.name, False, lines, counter)


def _cypher_ident(*parts: str) -> str:
    """Identificador de variable Cypher valido a partir de nombres arbitrarios.

    Los nombres de tabla pueden traer caracteres ilegales en un identificador —
    p. ej. un nombre cualificado por esquema, `accounting.order`, cuyo punto
    rompe el parser (spec 005 H14). Se sustituye todo lo que no sea alfanumerico
    o guion bajo.
    """
    raw = "_".join(parts)
    return re.sub(r"[^0-9A-Za-z_]", "_", raw)


def generate_cypher(
    pg_schema: PostgresSchema,
    redis_pattern: RedisKeyPattern,
    redis_live_stats: dict,
    json_schema: JsonSchema,
) -> str:
    lines: list[str] = []

    lines += [
        "// ============================================================",
        "// Phase 1 Step 3 — Database Schema Enrichment",
        "// Adds schema nodes to existing Database nodes in the graph",
        "// ============================================================",
        "",
    ]

    # ------------------------------------------------------------------
    # PostgreSQL
    # ------------------------------------------------------------------
    lines += [
        "// --- PostgreSQL: SchemaTable and SchemaColumn nodes ---",
        f'// Certainty: {pg_schema.certainty} | Database: {pg_schema.database}',
        "",
    ]
    for table in pg_schema.tables:
        t_var = _cypher_ident('t', table.name)
        lines.append(
            f'MERGE ({t_var}:SchemaTable {{name: "{_esc(table.name)}", '
            f'database: "{_esc(pg_schema.database)}", '
            f'certainty: "{pg_schema.certainty}"}});'
        )
        lines.append(
            f'MATCH (db:Database {{engine: "PostgreSQL"}}), '
            f'({t_var}:SchemaTable {{name: "{_esc(table.name)}"}}) '
            f'MERGE (db)-[:HAS_TABLE]->({t_var});'
        )
        for col in table.columns:
            c_var = _cypher_ident('c', table.name, col.name)
            lines.append(
                f'MERGE ({c_var}:SchemaColumn {{{_col_cypher_props(col)}, '
                f'table: "{_esc(table.name)}"}});'
            )
            lines.append(
                f'MATCH ({t_var}:SchemaTable {{name: "{_esc(table.name)}"}}), '
                f'({c_var}:SchemaColumn {{name: "{_esc(col.name)}", table: "{_esc(table.name)}"}}) '
                f'MERGE ({t_var})-[:HAS_COLUMN]->({c_var});'
            )
        lines.append("")

    # ------------------------------------------------------------------
    # Redis
    # ------------------------------------------------------------------
    lines += [
        "// --- Redis: RedisKeyPattern node ---",
        f'// Certainty: {redis_pattern.certainty}',
        "",
    ]
    value_fields_json = json.dumps(redis_pattern.value_fields).replace('"', '\\"')
    live_stats_str = ""
    if redis_live_stats:
        live_stats_str = (
            f', live_total_keys: {redis_live_stats.get("total_keys", 0)}'
            f', live_key_types: "{_esc(str(redis_live_stats.get("key_types", {})))}"'
        )

    lines.append(
        f'MERGE (rk:RedisKeyPattern {{'
        f'pattern: "{_esc(redis_pattern.pattern)}", '
        f'key_type: "{redis_pattern.key_type}", '
        f'value_encoding: "{redis_pattern.value_encoding}", '
        f'value_proto_type: "{_esc(redis_pattern.value_proto_type)}", '
        f'ttl: "{redis_pattern.ttl}", '
        f'certainty: "{redis_pattern.certainty}"'
        f'{live_stats_str}}});'
    )
    lines.append(
        'MATCH (db:Database {engine: "Redis"}), (rk:RedisKeyPattern {pattern: '
        f'"{_esc(redis_pattern.pattern)}"}})'
        ' MERGE (db)-[:HAS_SCHEMA]->(rk);'
    )
    # Value fields as individual SchemaField children
    for vf in redis_pattern.value_fields:
        fname = vf["field"]
        ftype = vf.get("proto_type", "unknown")
        fnote = vf.get("note", "")
        lines.append(
            f'MERGE (rf_{fname}:SchemaField {{name: "{_esc(fname)}", '
            f'json_type: "protobuf", proto_type: "{_esc(ftype)}", '
            f'note: "{_esc(fnote)}"}});'
        )
        lines.append(
            f'MATCH (rk:RedisKeyPattern {{pattern: "{_esc(redis_pattern.pattern)}"}}), '
            f'(rf_{fname}:SchemaField {{name: "{_esc(fname)}"}}) '
            f'MERGE (rk)-[:HAS_FIELD]->(rf_{fname});'
        )
        if "nested" in vf:
            for nf in vf["nested"]:
                nname = nf["field"]
                ntype = nf.get("proto_type", "unknown")
                nnote = nf.get("note", "")
                lines.append(
                    f'MERGE (rf_{fname}_{nname}:SchemaField {{name: "{_esc(nname)}", '
                    f'json_type: "protobuf", proto_type: "{_esc(ntype)}", '
                    f'note: "{_esc(nnote)}"}});'
                )
                lines.append(
                    f'MATCH (rf_{fname}:SchemaField {{name: "{_esc(fname)}"}}), '
                    f'(rf_{fname}_{nname}:SchemaField {{name: "{_esc(nname)}"}}) '
                    f'MERGE (rf_{fname})-[:HAS_FIELD]->(rf_{fname}_{nname});'
                )
    lines.append("")

    # ------------------------------------------------------------------
    # JSON
    # ------------------------------------------------------------------
    if json_schema is not None:
        lines += [
            "// --- JSON: SchemaField nodes (products.json) ---",
            f'// Source: {json_schema.source_file} | Records: {json_schema.record_count}',
            "",
        ]
        counter = [0]

        for sf in json_schema.fields:
            _json_field_cypher(sf, None, True, lines, counter)

    lines.append("")
    return "\n".join(lines)


# ---------------------------------------------------------------------------
# Execute against Memgraph
# ---------------------------------------------------------------------------

def split_cypher_statements(cypher: str) -> list[str]:
    """Parte un script Cypher en sentencias respetando los literales de cadena.

    Un `split(";")` ingenuo corta tambien los `;` que viven DENTRO de una cadena
    entrecomillada — p. ej. una nota curada del perfil — y produce dos fragmentos
    invalidos (spec 005 H15).
    """
    stmts, buf, in_str, esc = [], [], False, False
    for ch in cypher:
        if esc:
            buf.append(ch); esc = False; continue
        if ch == "\\":
            buf.append(ch); esc = True; continue
        if ch == '"':
            in_str = not in_str; buf.append(ch); continue
        if ch == ";" and not in_str:
            stmts.append("".join(buf)); buf = []; continue
        buf.append(ch)
    if "".join(buf).strip():
        stmts.append("".join(buf))
    return stmts


def execute_on_memgraph(cypher: str, bolt_uri: str):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("ERROR: pip install neo4j")
        return

    driver = GraphDatabase.driver(bolt_uri, auth=("", ""))
    with driver.session() as session:
        for statement in split_cypher_statements(cypher):
            clean_lines = [l for l in statement.split("\n")
                           if not l.strip().startswith("//")]
            stmt = "\n".join(clean_lines).strip()
            if stmt:
                session.run(stmt)
                print(f"  OK: {stmt[:80]}...")
    driver.close()
    print("\nSchema enrichment pushed to Memgraph.")


# ---------------------------------------------------------------------------
# Pretty-print helpers
# ---------------------------------------------------------------------------

def _print_pg(schema: PostgresSchema):
    tag = f"[{schema.certainty.upper()}]"
    print(f"\n{'='*60}")
    print(f"PostgreSQL — database: {schema.database}  {tag}")
    print(f"{'='*60}")
    for tbl in schema.tables:
        print(f"\n  TABLE: {tbl.name}")
        print(f"  {'COLUMN':<30} {'TYPE':<20} {'NULL':<6} {'PK':<5} {'FK'}")
        print(f"  {'-'*75}")
        for col in tbl.columns:
            pk  = "YES" if col.is_primary_key else ""
            fk  = f"-> {col.references}" if col.is_foreign_key else ""
            nul = "YES" if col.nullable else "NO"
            print(f"  {col.name:<30} {col.data_type:<20} {nul:<6} {pk:<5} {fk}")


def _print_redis(pattern: RedisKeyPattern, stats: dict):
    tag = f"[{pattern.certainty.upper()}]"
    print(f"\n{'='*60}")
    print(f"Redis  {tag}")
    print(f"{'='*60}")
    print(f"  Key pattern   : {pattern.pattern}")
    print(f"  Key type      : {pattern.key_type}")
    print(f"  Value encoding: {pattern.value_encoding}")
    print(f"  Proto type    : {pattern.value_proto_type}")
    print(f"  TTL           : {pattern.ttl}")
    if stats:
        print(f"  Live stats    : {stats}")
    print(f"  Value fields:")
    for vf in pattern.value_fields:
        print(f"    {vf['field']} ({vf['proto_type']})"
              + (f"  # {vf['note']}" if vf.get('note') else ""))
        for nf in vf.get("nested", []):
            print(f"      -> {nf['field']} ({nf['proto_type']})"
                  + (f"  # {nf['note']}" if nf.get('note') else ""))


def _print_field(sf: JsonSchemaField, indent: int = 0):
    prefix = "  " * indent
    opt = "?" if sf.nullable else " "
    arr  = f"[{sf.array_item_type}]" if sf.array_item_type else ""
    print(f"{prefix}  {opt}{sf.name}: {sf.json_type}{arr}")
    for child in sf.children:
        _print_field(child, indent + 1)


def _print_json(schema: JsonSchema):
    print(f"\n{'='*60}")
    print(f"JSON — {schema.source_file}  ({schema.record_count} records)  [STATIC]")
    print(f"{'='*60}")
    for sf in schema.fields:
        _print_field(sf)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    ap = argparse.ArgumentParser(description="Phase 1 Step 3 — DB Schema Extractor")
    ap.add_argument("--output",   choices=["table", "json"], default="table")
    ap.add_argument("--execute",  action="store_true",
                    help="Push schema enrichment to Memgraph")
    ap.add_argument("--profile",  default=None,
                    help="System profile YAML (default: config/system_profile.yaml)")
    # PostgreSQL connection overrides (default: persistence.postgres.connection del perfil)
    ap.add_argument("--pg-host",     default=None)
    ap.add_argument("--pg-port",     type=int, default=None)
    ap.add_argument("--pg-db",       default=None)
    ap.add_argument("--pg-user",     default=None)
    ap.add_argument("--pg-password", default=None)
    # Redis connection overrides
    ap.add_argument("--redis-host", default="localhost")
    ap.add_argument("--redis-port", type=int, default=6379)
    args = ap.parse_args()

    prof = load_profile(args.profile)
    pg_conn = prof.pg_connection
    pg_host     = args.pg_host     if args.pg_host     is not None else pg_conn.get("host", "localhost")
    pg_port     = args.pg_port     if args.pg_port     is not None else int(pg_conn.get("port", 5432))
    pg_db       = args.pg_db       if args.pg_db       is not None else prof.pg_database
    pg_user     = args.pg_user     if args.pg_user     is not None else pg_conn.get("user", "")
    pg_password = args.pg_password if args.pg_password is not None else str(pg_conn.get("password", ""))

    def log(msg: str = ""):
        """Print progress to stderr so it never pollutes JSON stdout output."""
        print(msg, file=sys.stderr)

    log("Phase 1 - Step 3: Database Schema Extractor")
    log("=" * 60)

    # ── PostgreSQL ──────────────────────────────────────────────────────
    log("\n[1/3] Extracting PostgreSQL schema...")
    pg_schema = extract_postgres_schema(
        host=pg_host, port=pg_port,
        dbname=pg_db, user=pg_user, password=pg_password,
        fallback_tables=tables_from_profile(prof),
        schemas=prof.pg_schemas,
    )

    # ── Redis ───────────────────────────────────────────────────────────
    log("\n[2/3] Inspecting Redis keyspace...")
    redis_stats, redis_certainty = extract_redis_schema(
        host=args.redis_host, port=args.redis_port
    )
    redis_pattern = redis_pattern_from_profile(prof)
    if redis_certainty == "live":
        if redis_pattern is not None:
            redis_pattern.certainty = "live"

    # ── JSON ────────────────────────────────────────────────────────────
    # Bloque opcional: solo si el perfil declara persistence.json (spec 005 RF7).
    if prof.json_source is None:
        log("\n[3/3] JSON schema: el perfil no declara persistence.json, se omite.")
        json_schema = None
    else:
        log("\n[3/3] Inferring JSON schema...")
        json_schema = extract_json_schema(prof.json_source)
        log(f"  [JSON] Schema inferred from {json_schema.record_count} product records.")

    # ── Output ──────────────────────────────────────────────────────────
    if args.output == "json":
        def _col_dict(c: SchemaColumn):
            return {
                "name": c.name, "data_type": c.data_type,
                "nullable": c.nullable, "is_primary_key": c.is_primary_key,
                "is_foreign_key": c.is_foreign_key,
                "references": c.references, "note": c.note,
            }
        def _tbl_dict(t: SchemaTable):
            return {"name": t.name, "columns": [_col_dict(c) for c in t.columns]}
        def _sf_dict(sf: JsonSchemaField):
            d: dict = {"name": sf.name, "json_type": sf.json_type,
                       "nullable": sf.nullable}
            if sf.array_item_type:
                d["array_item_type"] = sf.array_item_type
            if sf.children:
                d["children"] = [_sf_dict(c) for c in sf.children]
            return d

        result = {
            "postgresql": {
                "database": pg_schema.database,
                "certainty": pg_schema.certainty,
                "tables": [_tbl_dict(t) for t in pg_schema.tables],
            },
            "redis": {
                "certainty": redis_pattern.certainty,
                "pattern": redis_pattern.pattern,
                "value_proto_type": redis_pattern.value_proto_type,
                "value_fields": redis_pattern.value_fields,
                "live_stats": redis_stats,
            },
            "json": None if json_schema is None else {
                "source_file": json_schema.source_file,
                "record_count": json_schema.record_count,
                "fields": [_sf_dict(f) for f in json_schema.fields],
            },
        }
        print(json.dumps(result, indent=2))
    else:
        _print_pg(pg_schema)
        _print_redis(redis_pattern, redis_stats)
        if json_schema is not None:
            _print_json(json_schema)

    # ── Cypher ──────────────────────────────────────────────────────────
    cypher = generate_cypher(pg_schema, redis_pattern, redis_stats, json_schema)
    out_file = prof.cypher_dir / "phase3_db_schema_enrichment.cypher"
    out_file.write_text(cypher, encoding="utf-8")
    log(f"\nCypher saved to: {out_file}")

    if args.execute:
        log("\nExecuting against Memgraph...")
        execute_on_memgraph(cypher, prof.bolt_uri)


if __name__ == "__main__":
    main()
