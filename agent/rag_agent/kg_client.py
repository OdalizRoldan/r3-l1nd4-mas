"""Thin Memgraph (Bolt) client used by the evaluation layer.

This is the *ground-truth oracle*: every structural claim a system makes (RAG
baseline now, MAS later) is checked against the Knowledge Graph through here.
Kept dependency-light and reusable so the Phase 3/4 MAS can import it too.

The KG has no generic `:Service` label — each service is a node whose label is
its PascalCase name and which also carries a `name` property. We therefore match
services by the `name` property and treat the set of names reachable via CALLS /
EXPOSES as the authoritative service vocabulary.
"""

from __future__ import annotations

import os
import re
from functools import lru_cache

DEFAULT_BOLT_URI = os.environ.get("MEMGRAPH_BOLT", "bolt://localhost:7687")


class KGClient:
    """Minimal read-only wrapper around a Memgraph Bolt session."""

    def __init__(self, uri: str = DEFAULT_BOLT_URI):
        from neo4j import GraphDatabase  # lazy import (optional dep)

        self._driver = GraphDatabase.driver(uri, auth=("", ""))

    # -- low level -----------------------------------------------------------
    def run(self, cypher: str, **params) -> list[dict]:
        with self._driver.session() as s:
            return s.run(cypher, **params).data()

    def scalar(self, cypher: str, **params):
        rows = self.run(cypher, **params)
        if not rows:
            return None
        return next(iter(rows[0].values()))

    def close(self) -> None:
        self._driver.close()

    def __enter__(self) -> "KGClient":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    # -- service vocabulary --------------------------------------------------
    @lru_cache(maxsize=1)
    def service_names(self) -> tuple[str, ...]:
        """Authoritative service names: anything that is an endpoint of CALLS
        or the source of EXPOSES. Cached for the lifetime of the client."""
        rows = self.run(
            """
            MATCH (a)-[:CALLS]->(b)
            WITH collect(a.name) + collect(b.name) AS ns
            RETURN ns
            UNION
            MATCH (s)-[:EXPOSES]->(:RpcMethod)
            RETURN collect(s.name) AS ns
            """
        )
        names: set[str] = set()
        for r in rows:
            names.update(n for n in (r.get("ns") or []) if n)
        return tuple(sorted(names))

    # -- structural queries used by the hallucination detector ---------------
    def calls_exists(self, source: str, target: str) -> bool:
        """Direct CALLS edge source -> target (case-insensitive on name)."""
        return bool(self.scalar(
            """
            MATCH (a)-[:CALLS]->(b)
            WHERE toLower(a.name) = toLower($a) AND toLower(b.name) = toLower($b)
            RETURN count(*) > 0
            """,
            a=source, b=target,
        ))

    def path_exists(self, source: str, target: str, max_hops: int = 4) -> bool:
        """Directed reachability source -> target over CALLS (1..max_hops).
        Memgraph rejects exists() in RETURN, so we match the path and LIMIT 1."""
        return bool(self.scalar(
            f"""
            MATCH (a)-[:CALLS *1..{int(max_hops)}]->(b)
            WHERE toLower(a.name) = toLower($a) AND toLower(b.name) = toLower($b)
            RETURN true AS reachable
            LIMIT 1
            """,
            a=source, b=target,
        ))

    def connected(self, x: str, y: str, max_hops: int = 4) -> bool:
        """Either direction reachable — used as the *conservative* test for
        'affects / cascade' style claims (only flag truly disconnected pairs)."""
        return self.path_exists(x, y, max_hops) or self.path_exists(y, x, max_hops)

    def callers_of(self, service: str) -> list[str]:
        return [r["name"] for r in self.run(
            """
            MATCH (a)-[:CALLS]->(b)
            WHERE toLower(b.name) = toLower($s)
            RETURN DISTINCT a.name AS name ORDER BY name
            """,
            s=service,
        )]


# --------------------------------------------------------------------------- #
# Service-mention extraction (text -> canonical KG names)
# --------------------------------------------------------------------------- #

def _variants(canonical: str) -> set[str]:
    """Surface forms of a service name we expect to see in free-text answers:
    'CheckoutService' -> {'checkoutservice', 'checkout service', 'checkout-service'}.

    We deliberately do NOT emit the bare root without the 'service' suffix
    (e.g. 'cart'): it caused false matches like 'redis-cart' -> CartService.
    """
    low = canonical.lower()
    spaced = re.sub(r"(?<=[a-z])(?=[A-Z])", " ", canonical).lower()  # camel -> words
    forms = {low, spaced, spaced.replace(" ", "-")}
    return {f for f in forms if len(f) >= 5}


def build_service_vocab(names: tuple[str, ...]) -> dict[str, str]:
    """Map every surface form -> canonical name, longest-first for greedy match."""
    vocab: dict[str, str] = {}
    for canonical in names:
        for form in _variants(canonical):
            vocab[form] = canonical
    return vocab


def extract_services(text: str, vocab: dict[str, str]) -> set[str]:
    """Canonical services explicitly mentioned in `text`."""
    low = text.lower()
    found: set[str] = set()
    # match longer surface forms first so 'productcatalogservice' wins over 'product'
    for form in sorted(vocab, key=len, reverse=True):
        if re.search(rf"\b{re.escape(form)}\b", low):
            found.add(vocab[form])
    return found
