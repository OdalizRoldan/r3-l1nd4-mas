"""Canonical entity names, kinds and the closed candidate set per system (contract §2).

Canonical name = the cAdvisor container name in ``metrics.csv``. Candidates are the
application services; datastores have evidence of their own but are never candidates;
infrastructure entities are dropped. The lists were read from the metric headers of all
RE2 cases (2026-12-09) and are fixed, not recomputed per case.
"""
from __future__ import annotations

OB_SERVICES = (
    "adservice", "cartservice", "checkoutservice", "currencyservice", "emailservice",
    "frontend", "paymentservice", "productcatalogservice", "recommendationservice",
    "shippingservice",
)
SS_SERVICES = ("carts", "catalogue", "front-end", "orders", "payment", "queue-master",
               "shipping", "user")
TT_SERVICES = (
    "ts-admin-basic-info-service", "ts-admin-order-service", "ts-admin-route-service",
    "ts-admin-travel-service", "ts-admin-user-service", "ts-assurance-service",
    "ts-auth-service", "ts-avatar-service", "ts-basic-service", "ts-cancel-service",
    "ts-config-service", "ts-consign-price-service", "ts-consign-service",
    "ts-contacts-service", "ts-execute-service", "ts-food-map-service", "ts-food-service",
    "ts-inside-payment-service", "ts-news-service", "ts-notification-service",
    "ts-order-other-service", "ts-order-service", "ts-payment-service",
    "ts-preserve-other-service", "ts-preserve-service", "ts-price-service",
    "ts-rebook-service", "ts-route-plan-service", "ts-route-service", "ts-seat-service",
    "ts-security-service", "ts-station-service", "ts-ticket-office-service",
    "ts-ticketinfo-service", "ts-train-service", "ts-travel-plan-service",
    "ts-travel-service", "ts-travel2-service", "ts-ui-dashboard", "ts-user-service",
    "ts-verification-code-service", "ts-voucher-service",
)

CANDIDATES: dict[str, frozenset[str]] = {
    "OB": frozenset(OB_SERVICES), "SS": frozenset(SS_SERVICES), "TT": frozenset(TT_SERVICES),
}
SLI: dict[str, str] = {"OB": "frontend", "SS": "front-end", "TT": "ts-ui-dashboard"}

# Trace serviceName -> canonical name. The only difference in RE2 (data_schema.md §4).
TRACE_ALIASES: dict[str, dict[str, str]] = {"OB": {"frontendservice": "frontend"}}

_DATASTORE_NAMES = frozenset({"redis", "rabbitmq"})
_DATASTORE_SUFFIXES = ("-db", "-mongo", "-mysql")


def kind(system: str, entity: str) -> str | None:
    """``service``, ``datastore`` or None (dropped: infrastructure, nodes, aggregates)."""
    if entity in CANDIDATES[system]:
        return "service"
    if entity in _DATASTORE_NAMES or entity.endswith(_DATASTORE_SUFFIXES):
        return "datastore"
    return None


def canonical_trace_service(system: str, name: str) -> str:
    return TRACE_ALIASES.get(system, {}).get(name, name)
