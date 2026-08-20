"""Cargador del System Profile (spec 003).

Lee config/system_profile.yaml (o el --profile que se pase), valida fail-fast
senalando la clave ofensora, aplica rename_map al cargar (unico punto de
renombre: el resto del pipeline solo ve nombres ya renombrados) y expone los
helpers de canonicalizacion que antes eran dicts hardcodeados en cada fase.

Nota: el modulo se llama system_profile (no profile, como decia plan.md) para
no colisionar con el modulo stdlib `profile` cuando las fases corren standalone
con sys.path[0] = kg_pipeline/.

Selftest (sin red, sin Memgraph):
    uv run python agent/kg_pipeline/system_profile.py --selftest
"""

from __future__ import annotations

import argparse
import copy
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).parent.parent.parent
DEFAULT_PROFILE_PATH = REPO_ROOT / "config" / "system_profile.yaml"


class ProfileError(ValueError):
    """Perfil invalido. El mensaje identifica la clave ofensora."""


@dataclass
class ServiceEntry:
    name: str            # canonico (ya renombrado si aplica)
    src_dir: str
    k8s_host: str
    deployment: str
    language: str
    port: int
    db: str | None


@dataclass
class GroundTruthCall:
    caller: str
    callee: str
    methods: list[str]
    protocol: str = "gRPC"   # el pipeline lo asumia siempre gRPC (spec 005 H10)


@dataclass
class SpecialEnvVar:
    """Env var que declara una dependencia fuera de la convencion del sufijo.

    `parse` selecciona como leer el host del valor:
      None    -> `host` o `host:puerto` (comportamiento historico)
      'dsn'   -> cadena de conexion, en cualquiera de sus dos formas estandar
    """
    default_host: str
    dep_type: str
    parse: str | None = None


def dsn_host(value: str) -> str | None:
    """Extrae el host de una cadena de conexion, sin credenciales.

    Cubre las dos formas estandar que aparecen en manifests reales:
      URI          postgres://user:pass@HOST/db?sslmode=disable
      palabra=valor  Host=HOST;Username=user;Password=pass;Database=db

    Generico por diseno: no conoce ningun sistema concreto. Devuelve None si el
    valor no encaja en ninguna de las dos formas.
    """
    if not value:
        return None
    if "://" in value:
        netloc = value.split("://", 1)[1].split("/", 1)[0]
        host = netloc.rsplit("@", 1)[-1]        # descarta user:pass
        return host.split(":", 1)[0] or None    # descarta el puerto
    for pair in value.split(";"):
        key, sep, val = pair.partition("=")
        if sep and key.strip().lower() == "host":
            return val.strip().split(":", 1)[0] or None
    return None


@dataclass
class SystemProfile:
    name: str
    repo_path: Path            # absoluta
    proto_file: Path           # absoluta
    src_dir: Path              # absoluta
    manifests_dir: Path        # absoluta
    client_patterns: dict[str, re.Pattern]
    client_globs: dict[str, str]      # lang -> glob; extiende la tabla de la fase 1
    client_suffixes: list[str]
    dep_env_var_suffix: str
    special_env_vars: dict[str, SpecialEnvVar]
    skip_env_vars: set[str]
    services: dict[str, ServiceEntry]              # orden del YAML preservado
    non_graph_workloads: dict[str, str]            # deployment -> canonico
    infrastructure: dict[str, str]                 # host -> engine
    calls: list[GroundTruthCall]
    pg_database: str
    pg_connection: dict
    pg_evidence: str
    pg_schemas: list[str]        # esquemas a introspeccionar (default: public)
    pg_tables: list[dict]
    redis_evidence: str
    redis_key_pattern: dict
    json_source: Path | None   # absoluta; None si el sistema no usa JSON
    bolt_uri: str
    cypher_dir: Path           # absoluta
    rename_map: dict[str, str]
    # Lookups internos (post-rename)
    _by_proto: dict[str, str] = field(default_factory=dict)       # nombre original -> canonico
    _by_host: dict[str, str] = field(default_factory=dict)        # k8s host -> canonico/engine
    _by_deployment: dict[str, str] = field(default_factory=dict)  # deployment -> canonico

    # -- helpers (mismas semanticas que los dicts que sustituyen) --------------

    def canonical_from_proto(self, proto_name: str) -> str | None:
        return self._by_proto.get(proto_name)

    def canonical_from_host(self, host: str) -> str | None:
        """k8s hostname -> canonico; hosts de infraestructura -> engine
        (mismo contrato que HOST_TO_CANONICAL de la fase 2)."""
        return self._by_host.get(host)

    def canonical_from_deployment(self, deployment: str) -> str | None:
        return self._by_deployment.get(deployment)

    def canonical_from_src(self, file_path: str) -> str | None:
        """Atribuye un archivo fuente a su servicio por substring del src_dir
        (mismo contrato que detect_caller/SERVICE_SRC_MAP de la fase 1)."""
        for entry in self.services.values():
            if entry.src_dir in str(file_path):
                return entry.name
        return None


def _req(d: dict, key: str, ctx: str):
    if not isinstance(d, dict) or key not in d:
        raise ProfileError(f"falta la clave '{ctx}.{key}' en el perfil")
    return d[key]


def _build(raw: dict, base_dir: Path) -> SystemProfile:
    """Construye y valida un SystemProfile desde el YAML ya parseado.
    `base_dir` = raiz del repo (las rutas del perfil son relativas a ella)."""
    if not isinstance(raw, dict):
        raise ProfileError("el perfil no es un mapping YAML")

    system = _req(raw, "system", "")
    conv = _req(raw, "conventions", "")
    services_raw = _req(raw, "services", "")
    gt = _req(raw, "ground_truth", "")
    pers = _req(raw, "persistence", "")
    memgraph = _req(raw, "memgraph", "")
    output = _req(raw, "output", "")
    infra_raw = raw.get("infrastructure", {}) or {}
    non_graph = dict(raw.get("non_graph_workloads", {}) or {})
    rename_map = dict(raw.get("rename_map", {}) or {})

    repo_path = base_dir / _req(system, "repo_path", "system")
    profile_name = _req(system, "name", "system")
    proto_file = repo_path / _req(system, "proto_file", "system")
    src_dir = repo_path / _req(system, "src_dir", "system")
    manifests_dir = repo_path / _req(system, "manifests_dir", "system")

    # Regex de clientes: deben compilar
    patterns: dict[str, re.Pattern] = {}
    for lang, pat in (_req(conv, "client_patterns", "conventions") or {}).items():
        try:
            patterns[lang] = re.compile(pat)
        except re.error as e:
            raise ProfileError(
                f"regex invalida en 'conventions.client_patterns.{lang}': {e}") from e
    if not patterns:
        raise ProfileError("'conventions.client_patterns' esta vacio")

    special = {}
    for env, spec in (conv.get("special_env_vars", {}) or {}).items():
        ctx_env = f"conventions.special_env_vars.{env}"
        parse_mode = spec.get("parse")
        if parse_mode not in (None, "dsn"):
            raise ProfileError(f"'{ctx_env}.parse' = '{parse_mode}' no es un modo "
                               f"valido (admitidos: dsn)")
        special[env] = SpecialEnvVar(
            default_host=_req(spec, "default_host", ctx_env),
            dep_type=_req(spec, "dep_type", ctx_env),
            parse=parse_mode,
        )

    infrastructure = {host: _req(spec, "engine", f"infrastructure.{host}")
                      for host, spec in infra_raw.items()}

    # rename_map: solo canonicos existentes, sin colisiones
    original_names = list(services_raw.keys())
    for orig, alias in rename_map.items():
        if orig not in services_raw:
            raise ProfileError(f"'rename_map.{orig}' no es un servicio del registro")
        if alias in services_raw and alias not in rename_map:
            raise ProfileError(f"'rename_map.{orig}: {alias}' colisiona con un "
                               f"servicio existente no renombrado")
    if len(set(rename_map.values())) != len(rename_map):
        raise ProfileError("'rename_map' tiene alias duplicados")

    def r(n: str) -> str:
        return rename_map.get(n, n)

    # Registro de servicios (validado + renombrado, orden preservado)
    allowed_engines = set(infrastructure.values()) | {"JSON"}  # JSON: archivo, sin host
    services: dict[str, ServiceEntry] = {}
    for orig_name, spec in services_raw.items():
        ctx = f"services.{orig_name}"
        db = spec.get("db")
        if db is not None and db not in allowed_engines:
            raise ProfileError(f"'{ctx}.db' = '{db}' no corresponde a ningun engine "
                               f"de 'infrastructure' (ni JSON)")
        entry = ServiceEntry(
            name=r(orig_name),
            src_dir=_req(spec, "src_dir", ctx),
            k8s_host=_req(spec, "k8s_host", ctx),
            deployment=_req(spec, "deployment", ctx),
            language=_req(spec, "language", ctx),
            port=int(spec.get("port") or 0),
            db=db,
        )
        services[entry.name] = entry

    # Ground truth (validado contra nombres ORIGINALES, luego renombrado)
    calls: list[GroundTruthCall] = []
    for i, c in enumerate(_req(gt, "calls", "ground_truth") or []):
        ctx = f"ground_truth.calls[{i}]"
        caller, callee = _req(c, "caller", ctx), _req(c, "callee", ctx)
        methods = _req(c, "methods", ctx)
        for who in (caller, callee):
            if who not in original_names:
                raise ProfileError(f"'{ctx}' refiere a '{who}', que no existe en 'services'")
        if not methods:
            raise ProfileError(f"'{ctx}.methods' esta vacio")
        calls.append(GroundTruthCall(caller=r(caller), callee=r(callee),
                                     methods=list(methods),
                                     protocol=c.get("protocol", "gRPC")))

    # Bloques de persistencia OPCIONALES: un sistema declara solo los motores que
    # usa. Exigir la triada postgres+redis+json codificaba la forma del primer
    # sistema perfilado en el esquema (spec 005 RF7). Si un bloque esta presente
    # se sigue exigiendo completo, para que un bloque a medias falle claro.
    pg = pers.get("postgres") or {}
    redis = pers.get("redis") or {}
    json_p = pers.get("json") or {}

    prof = SystemProfile(
        name=profile_name,
        repo_path=repo_path,
        proto_file=proto_file,
        src_dir=src_dir,
        manifests_dir=manifests_dir,
        client_patterns=patterns,
        client_globs=dict(conv.get("client_globs", {}) or {}),
        client_suffixes=list(conv.get("client_suffixes", []) or []),
        dep_env_var_suffix=_req(conv, "dep_env_var_suffix", "conventions"),
        special_env_vars=special,
        skip_env_vars=set(conv.get("skip_env_vars", []) or []),
        services=services,
        non_graph_workloads=non_graph,
        infrastructure=infrastructure,
        calls=calls,
        pg_database=_req(pg, "database", "persistence.postgres") if pg else "",
        pg_connection=dict(_req(pg, "connection", "persistence.postgres")) if pg else {},
        pg_evidence=pg.get("evidence", ""),
        pg_schemas=list(pg.get("schemas") or ["public"]),
        pg_tables=list(_req(pg, "inferred_tables", "persistence.postgres")) if pg else [],
        redis_evidence=redis.get("evidence", ""),
        redis_key_pattern=dict(_req(redis, "key_pattern", "persistence.redis")) if redis else {},
        json_source=(repo_path / _req(json_p, "source_file", "persistence.json")
                     if json_p else None),
        bolt_uri=_req(memgraph, "bolt_uri", "memgraph"),
        cypher_dir=base_dir / _req(output, "cypher_dir", "output"),
        rename_map=rename_map,
    )

    # Lookups post-rename. Los identificadores de artefactos (hosts, deployments,
    # src dirs, nombres del proto) NO se renombran: son los del repo real.
    for orig_name, spec in services_raw.items():
        prof._by_proto[orig_name] = r(orig_name)
        prof._by_host[spec["k8s_host"]] = r(orig_name)
        prof._by_deployment[spec["deployment"]] = r(orig_name)
    for host, engine in infrastructure.items():
        prof._by_host[host] = engine
    for deployment, canonical in non_graph.items():
        prof._by_deployment[deployment] = r(canonical)

    return prof


def load_profile(path: str | Path | None = None) -> SystemProfile:
    """Carga y valida el perfil. Aborta con ProfileError si es invalido."""
    p = Path(path) if path else DEFAULT_PROFILE_PATH
    if not p.exists():
        raise ProfileError(f"no existe el perfil: {p}")
    raw = yaml.safe_load(p.read_text(encoding="utf-8"))
    prof = _build(raw, REPO_ROOT)
    for attr in ("proto_file", "src_dir", "manifests_dir", "json_source"):
        val = getattr(prof, attr)
        if val is None:      # ruta opcional no declarada
            continue
        if not val.exists():
            raise ProfileError(f"la ruta '{attr}' del perfil no existe: "
                               f"{val} (submodulo inicializado?)")
    return prof


# ---------------------------------------------------------------------------
# Selftest
# ---------------------------------------------------------------------------

def _selftest() -> int:
    results: list[tuple[str, bool, str]] = []

    def check(name: str, cond: object, detail: str = ""):
        results.append((name, bool(cond), detail))

    # Las expectativas se derivan del propio perfil (cero identificadores del
    # sistema en este codigo — CA2); la completitud de la transcripcion la
    # cubre el golden test de la spec (CA1), mucho mas fuerte.
    raw = yaml.safe_load(DEFAULT_PROFILE_PATH.read_text(encoding="utf-8"))

    # 1. El perfil default carga y los lookups reproducen su propio registro
    prof = load_profile()
    check("servicios no vacios", len(prof.services) > 0)
    check("ground truth no vacio", len(prof.calls) > 0)
    check("tablas PG curadas no vacias", len(prof.pg_tables) > 0)
    entry = next(iter(prof.services.values()))
    check("host lookup", prof.canonical_from_host(entry.k8s_host) == entry.name)
    check("deployment lookup",
          prof.canonical_from_deployment(entry.deployment) == entry.name)
    check("src lookup",
          prof.canonical_from_src(f"src/{entry.src_dir}/main.go") == entry.name)
    if prof.infrastructure:
        host, engine = next(iter(prof.infrastructure.items()))
        check("infra host -> engine", prof.canonical_from_host(host) == engine)

    # 2. Clave faltante -> error que la senala
    broken = copy.deepcopy(raw)
    del broken["system"]["proto_file"]
    try:
        _build(broken, REPO_ROOT)
        check("clave faltante rechazada", False, "no lanzo ProfileError")
    except ProfileError as e:
        check("clave faltante rechazada", "system.proto_file" in str(e), str(e))

    # 3. Referencia cruzada rota -> error que la senala
    broken = copy.deepcopy(raw)
    broken["ground_truth"]["calls"][0]["caller"] = "__NoSuchService__"
    try:
        _build(broken, REPO_ROOT)
        check("referencia rota rechazada", False, "no lanzo ProfileError")
    except ProfileError as e:
        check("referencia rota rechazada", "__NoSuchService__" in str(e), str(e))

    # 4. rename_map se aplica en todos los puntos de canonicalizacion
    renamed_raw = copy.deepcopy(raw)
    target = renamed_raw["ground_truth"]["calls"][0]["caller"]
    alias = "__RenamedService__"
    renamed_raw["rename_map"] = {target: alias}
    rprof = _build(renamed_raw, REPO_ROOT)
    t_entry = raw["services"][target]
    check("rename: registro", alias in rprof.services
          and target not in rprof.services)
    check("rename: ground truth",
          any(c.caller == alias for c in rprof.calls)
          and not any(target in (c.caller, c.callee) for c in rprof.calls))
    check("rename: host lookup",
          rprof.canonical_from_host(t_entry["k8s_host"]) == alias)
    check("rename: proto lookup", rprof.canonical_from_proto(target) == alias)

    print("\n=== system_profile selftest ===")
    ok = True
    for name, passed, detail in results:
        tag = "PASS" if passed else "FAIL"
        suffix = f"  -> {detail}" if (not passed and detail) else ""
        print(f"[{tag}] {name}{suffix}")
        ok = ok and passed
    print("=" * 31)
    print("ALL GREEN" if ok else "SELFTEST FAILED")
    return 0 if ok else 1


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="System Profile loader (spec 003)")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--profile", default=None, help="Ruta del perfil a validar")
    args = ap.parse_args()
    if args.selftest:
        sys.exit(_selftest())
    prof = load_profile(args.profile)
    print(f"[OK] perfil '{prof.name}': {len(prof.services)} servicios, "
          f"{len(prof.calls)} llamadas curadas, "
          f"{len(prof.pg_tables)} tablas PG, rename_map={prof.rename_map or 'vacio'}")
