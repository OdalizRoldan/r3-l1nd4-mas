"""MAS-KG package (Etapa 1) — multi-agent root-cause analysis over the service
topology Knowledge Graph. See specs/001-mas-etapa1/ for spec, plan and tasks.

Importing this package is cheap: the Bolt driver / neo4j import is deferred until a
KGClient is actually instantiated.
"""

from .kg_tools import KGTools, ToolResult

__all__ = ["KGTools", "ToolResult"]
