"""``rag`` backend: the five knowledge tools answered by retrieval (spec 007 plan §5, RDS-041).

Each tool call becomes one natural-language query built from the tool name and its
arguments; the query is embedded and the top-k chunks of the RAG corpus are returned as the
result text, each headed by its file path and line range. The backend does not parse,
filter or rank the chunks beyond the vector score: reading them is the agent's job, as in
any RAG baseline.

Arguments are checked exactly as in the ``kg`` backend (canonical names, same errors). The
query templates name only the tool's intent and the entities passed in, never the system.

Boilerplate (RCE-011): the lines of the standard license header (copyright line, Apache 2.0
notice) are removed from the chunk text shown to the model. One fixed rule for every system
and file; retrieval itself (vectors, ranking, k) is unchanged, so the same chunks are
returned, only without the header lines, which carry no information about the system and
cost input tokens.
"""
from __future__ import annotations

import re

from agent_v2.knowledge.interface import (TOOL_SPECS, EntityNames, KnowledgeBackend, ToolResult,
                                          load_kg, validate_args)

DEFAULT_K = 5

QUERIES = {
    "get_dependencies": ("Which services, operations and data stores does {service} call or "
                         "connect to? Client calls, service addresses and database connection "
                         "settings of {service}."),
    "get_dependents": ("Which services call {service} or use it? Code or configuration in other "
                       "services that references {service}."),
    "get_paths": ("How does {source} reach {target}, directly or through other services? Calls "
                  "made by {source} and calls into {target}."),
    "get_datastores": ("Which databases or caches does {service} read or write? Database "
                       "driver, connection and data store configuration of {service}."),
    "describe_service": ("What does {service} do? Operations exposed by {service}, its API "
                         "contract, implementation language and deployment."),
}


_LICENSE_LINE = re.compile(
    r"^\s*(?:#|//|/?\*+|<!--)?\s*(?:"
    r"Copyright (?:\(c\) )?\d{4}.*|"
    r"Licensed under the Apache License.*|"
    r"you may not use this file except in compliance with the License\.?|"
    r"You may obtain a copy of the License at|"
    r"https?://www\.apache\.org/licenses/LICENSE-2\.0|"
    r"Unless required by applicable law or agreed to in writing, software|"
    r"distributed under the License is distributed on an \"AS IS\" BASIS,|"
    r"WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied\.|"
    r"See the License for the specific language governing permissions and|"
    r"limitations under the License\.?"
    r")\s*(?:\*/|-->)?\s*$")
_BLANK_COMMENT = re.compile(r"^\s*(?:#|//|/?\*+/?)?\s*$")


def strip_license(text: str) -> str:
    """Remove license-header lines from a chunk, keeping its ``File:`` heading line and
    collapsing the comment-only blank lines the header leaves behind."""
    lines = text.splitlines()
    head, body = lines[:1], lines[1:]
    if not any(_LICENSE_LINE.match(l) for l in body):
        return text
    kept = [l for l in body if not _LICENSE_LINE.match(l)]
    while kept and _BLANK_COMMENT.match(kept[0]):
        kept.pop(0)
    return "\n".join(head + kept)


def build_query(tool: str, args: dict) -> str:
    return QUERIES[tool].format(**args)


class RAGBackend(KnowledgeBackend):
    name = "rag"

    def __init__(self, system: str, embedder=None, index=None, k: int = DEFAULT_K,
                 embedder_id: str | None = None, kg: dict | None = None,
                 candidates: frozenset[str] | None = None):
        """Perturbed runs pass the renamed ``kg`` (names only), its ``candidates`` and the
        renamed ``index`` (agent_v2/perturbation/apply.py)."""
        super().__init__(system)
        self.names = EntityNames.from_kg(kg if kg is not None else load_kg(self.system), candidates)
        if index is None:
            from agent_v2.knowledge.rag.index import load_index
            if embedder_id is None:
                raise ValueError("rag backend needs an index or an embedder_id")
            index = load_index(self.system, embedder_id)
        if embedder is None:
            from agent_v2.knowledge.rag.embedders import make_embedder
            embedder = make_embedder(index.manifest["embedder"]["id"])
        if embedder.id != index.manifest["embedder"]["id"]:
            raise ValueError(f"index built with {index.manifest['embedder']['id']!r}, "
                             f"query embedder is {embedder.id!r}")
        self.embedder, self.index, self.k = embedder, index, k

    def tool_specs(self):
        return TOOL_SPECS

    def call(self, tool: str, args: dict) -> ToolResult:
        err = validate_args(self.names, tool, args)
        if err:
            return ToolResult(tool, dict(args) if isinstance(args, dict) else {}, False, error=err)
        q = build_query(tool, {k: v for k, v in args.items() if k != "max_hops"})
        hits = self.index.search(self.embedder.embed_query(q), self.k)
        return ToolResult(tool, dict(args), True,
                          lines=[strip_license(c.text) for c, _ in hits],
                          refs=[c.id for c, _ in hits])
