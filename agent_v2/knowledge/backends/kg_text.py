"""``kg_text`` backend: the whole KG serialised as text in the context (arm A5).

Contract §11 (approved 2026-12-09): no tools; the serialisation goes into the context and
counts against the input budget. It carries the same facts the ``kg`` tools can return
(entities with kind and language, call/use relations with the operation, exposed
operations), in canonical names, sorted, so the text is deterministic. Provenance fields
(sources, rules, confidence) are left out, as they are in the ``kg`` tool results.
"""
from __future__ import annotations

from agent_v2.knowledge.interface import EntityNames, KnowledgeBackend, load_kg

_RELS = ("CALLS", "DEPENDS_ON", "USES_DB")


def serialise(kg: dict, candidates: frozenset[str] | None = None) -> str:
    names = EntityNames.from_kg(kg, candidates)
    canon = names.to_canonical
    nodes = {n["name"]: n for n in kg["nodes"]}
    ent_lines, rel_lines, exp = [], set(), {}
    for c in sorted(names.to_node):
        n = nodes[names.to_node[c]]
        lang = f", language {n['language']}" if n.get("language") else ""
        ent_lines.append(f"{c}: {n['kind']}{lang}")
    for e in kg["edges"]:
        if e["type"] in _RELS and e["src"] in canon and e["dst"] in canon:
            m = f" ({e['method']})" if e.get("method") else ""
            rel_lines.add(f"{canon[e['src']]} {e['type']} {canon[e['dst']]}{m}")
        elif e["type"] == "EXPOSES" and e["src"] in canon and e.get("method"):
            exp.setdefault(canon[e["src"]], []).append(e["method"])
    out = ["Entities:", *ent_lines, "", "Relations:", *sorted(rel_lines), "",
           "Exposed operations:"]
    out += [f"{s}: {'; '.join(sorted(ms))}" for s, ms in sorted(exp.items())]
    return "\n".join(out) + "\n"


class KGTextBackend(KnowledgeBackend):
    name = "kg_text"

    def __init__(self, system: str, kg: dict | None = None,
                 candidates: frozenset[str] | None = None):
        """``kg``/``candidates``: a renamed KG and its candidate set (perturbed runs)."""
        super().__init__(system)
        self._text = serialise(kg if kg is not None else load_kg(self.system), candidates)

    def context(self) -> str:
        return self._text
