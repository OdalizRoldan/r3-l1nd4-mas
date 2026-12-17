"""``kg`` backend: the five knowledge tools as parameterised Cypher over Memgraph.

Each result carries the Cypher text it ran in ``refs`` (L0 principle: facts cite their
query). Nodes are matched by ``name`` plus ``kg_version`` and ``system`` (there is no
generic ``:Service`` label). Arguments and results are canonical names; the KG node names
are mapped at this boundary only (``EntityNames``).

The executor is injectable: ``MemgraphExecutor`` for runs (refuses the frozen 7687/7688
stacks), any object with ``run(query, params) -> list[dict]`` for tests.
"""
from __future__ import annotations

from typing import Any, Protocol

from agent_v2.knowledge.interface import (MAX_PATHS, PROFILES, EntityNames, KnowledgeBackend,
                                          TOOL_SPECS, ToolResult, load_kg, validate_args)

_SCOPE = "kg_version: 'v2', system: $system"
_REL = "CALLS|DEPENDS_ON|USES_DB"

Q_DEPENDENCIES = (f"MATCH (a {{name: $name, {_SCOPE}}})-[r:{_REL}]->(b) "
                  "RETURN type(r) AS rel, b.name AS other, r.method AS method "
                  "ORDER BY rel, other, method")
Q_DEPENDENTS = (f"MATCH (b)-[r:{_REL}]->(a {{name: $name, {_SCOPE}}}) "
                "RETURN type(r) AS rel, b.name AS other, r.method AS method "
                "ORDER BY rel, other, method")
Q_DATASTORES = (f"MATCH (a {{name: $name, {_SCOPE}}})-[r:USES_DB]->(b) "
                "RETURN b.name AS other ORDER BY other")
Q_DESCRIBE = (f"MATCH (a {{name: $name, {_SCOPE}}}) "
              "OPTIONAL MATCH (a)-[r:EXPOSES]->() "
              "RETURN a.kind AS kind, a.language AS language, collect(r.method) AS methods")
# The hop bound cannot be a parameter in a variable-length pattern; it is an int already
# validated to 1..MAX_HOPS before formatting.
Q_PATHS = (f"MATCH p = (a {{name: $source, {_SCOPE}}})-[:{_REL} *1..__HOPS__]->"
           f"(b {{name: $target, {_SCOPE}}}) "
           "RETURN [n IN nodes(p) | n.name] AS path")

MAX_METHODS = 30


class Executor(Protocol):
    def run(self, query: str, params: dict) -> list[dict]: ...


class MemgraphExecutor:
    def __init__(self, uri: str, system: str):
        from neo4j import GraphDatabase

        from agent_v2.kg.model import check_bolt_uri
        check_bolt_uri(uri)
        self._driver = GraphDatabase.driver(uri, auth=None)
        self._system = system
        n = self.run("MATCH (n {kg_version: 'v2', system: $system}) RETURN count(n) AS c",
                     {"system": system})[0]["c"]
        if not n:
            raise RuntimeError(f"no v2 {system} graph at {uri}; load it with agent_v2/kg/cli.py")

    def run(self, query: str, params: dict) -> list[dict]:
        with self._driver.session() as s:
            return [r.data() for r in s.run(query, **params)]

    def close(self) -> None:
        self._driver.close()


def default_executor(system: str) -> MemgraphExecutor:
    from agent_v2.kg.model import load_profile
    prof = load_profile(PROFILES[system])
    return MemgraphExecutor(prof.bolt_uri, prof.raw["system"])


class KGBackend(KnowledgeBackend):
    name = "kg"

    def __init__(self, system: str, executor: Executor | None = None, kg: dict | None = None,
                 candidates: frozenset[str] | None = None):
        """Perturbed runs pass the renamed ``kg``, its ``candidates`` and an executor bound
        to a separate stack holding the renamed graph (see agent_v2/perturbation/apply.py)."""
        super().__init__(system)
        if kg is not None and executor is None:
            raise ValueError("a renamed KG needs an executor for its own Memgraph stack")
        kg = kg if kg is not None else load_kg(self.system)
        self.names = EntityNames.from_kg(kg, candidates)
        self.kg_system = kg["system"]                     # RE2-OB, as stored on the nodes
        self.ex = executor if executor is not None else default_executor(self.system)

    def tool_specs(self) -> list[dict[str, Any]]:
        return TOOL_SPECS

    def _c(self, node_name: str) -> str | None:
        """Canonical name, or None for nodes outside the entity set (load generator)."""
        return self.names.to_canonical.get(node_name)

    def call(self, tool: str, args: dict) -> ToolResult:
        args = dict(args) if isinstance(args, dict) else args
        err = validate_args(self.names, tool, args)
        if err:
            return ToolResult(tool, args if isinstance(args, dict) else {}, False, error=err)
        return getattr(self, "_" + tool)(args)

    def _q(self, q: str, **params) -> list[dict]:
        return self.ex.run(q, {"system": self.kg_system, **params})

    def _relations(self, tool: str, args: dict, q: str, outgoing: bool) -> ToolResult:
        me = args["service"]
        rows = self._q(q, name=self.names.to_node[me])
        grouped: dict[tuple[str, str], list[str]] = {}
        for r in rows:
            if self._c(r["other"]) is None:
                continue
            key = (r["rel"], self._c(r["other"]))
            grouped.setdefault(key, [])
            if r.get("method"):
                grouped[key].append(r["method"])
        lines = []
        for (rel, other), methods in sorted(grouped.items()):
            src, dst = (me, other) if outgoing else (other, me)
            m = f" ({'; '.join(sorted(set(methods)))})" if methods else ""
            lines.append(f"{src} {rel} {dst}{m}")
        return ToolResult(tool, args, True, lines or ["(none)"], [q])

    def _get_dependencies(self, args: dict) -> ToolResult:
        return self._relations("get_dependencies", args, Q_DEPENDENCIES, True)

    def _get_dependents(self, args: dict) -> ToolResult:
        return self._relations("get_dependents", args, Q_DEPENDENTS, False)

    def _get_datastores(self, args: dict) -> ToolResult:
        rows = self._q(Q_DATASTORES, name=self.names.to_node[args["service"]])
        lines = sorted({f"{args['service']} USES_DB {self._c(r['other'])}" for r in rows
                        if self._c(r["other"]) is not None})
        return ToolResult("get_datastores", args, True, lines or ["(none)"], [Q_DATASTORES])

    def _describe_service(self, args: dict) -> ToolResult:
        rows = self._q(Q_DESCRIBE, name=self.names.to_node[args["service"]])
        r = rows[0] if rows else {"kind": None, "language": None, "methods": []}
        methods = sorted({m for m in r.get("methods") or [] if m})
        shown = methods[:MAX_METHODS]
        more = f" (+{len(methods) - len(shown)} more)" if len(methods) > len(shown) else ""
        lines = [f"{args['service']}: kind {r.get('kind')}"
                 + (f", language {r['language']}" if r.get("language") else ""),
                 f"exposed operations ({len(methods)}): "
                 + ("; ".join(shown) + more if shown else "none recorded")]
        return ToolResult("describe_service", args, True, lines, [Q_DESCRIBE])

    def _get_paths(self, args: dict) -> ToolResult:
        hops = args.get("max_hops", 3)
        q = Q_PATHS.replace("__HOPS__", str(hops))
        rows = self._q(q, source=self.names.to_node[args["source"]],
                       target=self.names.to_node[args["target"]])
        paths = sorted({tuple(self._c(n) for n in r["path"]) for r in rows
                        if all(self._c(n) is not None for n in r["path"])},
                       key=lambda p: (len(p), p))
        lines = [" -> ".join(p) for p in paths[:MAX_PATHS]]
        if len(paths) > MAX_PATHS:
            lines.append(f"(+{len(paths) - MAX_PATHS} more paths)")
        return ToolResult("get_paths", {**args, "max_hops": hops}, True,
                          lines or ["(no path)"], [q])
