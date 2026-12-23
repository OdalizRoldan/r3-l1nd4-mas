"""Rewriter pass 3: original names glued inside longer identifiers (RDS-044 / RCE-025).

Offline: the versioned KG exports and rename maps, no model or embedding calls. The leak
check mirrors the extended gate (BM25 identifier terms and their joined words).
"""
from __future__ import annotations

import pytest

from agent_v2.knowledge.rag.lexical import tokenize
from agent_v2.perturbation.gate import joined_words
from agent_v2.perturbation.leak_test import rename_tokens, scan
from agent_v2.perturbation.rename_map import (RenameMap, Rewriter, _styled, build_map, camel,
                                              load_kg_export)


@pytest.fixture(scope="module")
def kgs():
    return {s: load_kg_export(s) for s in ("OB", "TT")}


@pytest.fixture(scope="module")
def rw(kgs):
    return {s: Rewriter(build_map(kgs[s], s)) for s in kgs}


def _e(rw, s, token):
    return rw[s].rmap.entries[token]


def _lower_camel(neutral):
    c = camel(neutral)
    return c[:1].lower() + c[1:]


def _gate_hits(text, kg, system):
    """What the extended gate sees of ``text``: BM25 terms plus their joined words."""
    terms = tokenize(text)
    joined = sorted({j for t in terms for j in joined_words(t)})
    return scan([" ".join(terms), " ".join(joined), text], rename_tokens(kg, system))


@pytest.mark.parametrize("src, token, fmt", [
    ("frontendServer", "frontend", "{lc}Server"),
    ("frontendMessage", "frontend", "{lc}Message"),
    ("fe.convertCurrency", "Convert", "fe.{lc}Currency"),
    ("cs.chargeCard", "Charge", "cs.{lc}Card"),
    ("annotationsOnlyForCartservice", "cartservice", "annotationsOnlyFor{pc}"),
])
def test_ob_glued_names(rw, src, token, fmt):
    n = _e(rw, "OB", token)
    assert rw["OB"].text(src) == fmt.format(lc=_lower_camel(n), pc=camel(n))


@pytest.mark.parametrize("src, token, fmt", [
    ("OrderServiceImpl", "orderservice", "{pc}Impl"),
    ("orderServiceImpl", "orderservice", "{lc}Impl"),
    ("TsOrderServiceImpl", "ts-order-service", "{pc}Impl"),
    ("adminUserServiceImpl", "adminuserservice", "{lc}Impl"),     # longest run wins
    ("Travel2ServiceImpl", "travel2service", "{pc}Impl"),        # digits are words
    ("AuthDto", "auth", "{pc}Dto"),
    ("BasicAuthDto", "auth", "Basic{pc}Dto"),
    ("createDefaultAuthUser", "auth", "createDefault{pc}User"),
    ("getAllUsers", "users", "getAll{pc}"),
    ("USER_SERVICE_IP_URI", "userservice", "{up}_IP_URI"),
    ("AUTHDto", "auth", "{up}Dto"),
    ("Food-Service", "foodservice", "{hy_pc}"),
    ("order.service.route-21", "orderservice", "{hy}.route-21"),
])
def test_tt_glued_names(rw, src, token, fmt):
    n = _e(rw, "TT", token)
    up = "_".join(p.upper() for p in n.split("-"))
    assert rw["TT"].text(src) == fmt.format(lc=_lower_camel(n), pc=camel(n), up=up, hy=n,
                                            hy_pc=n[:1].upper() + n[1:])


@pytest.mark.parametrize("s, src", [
    ("TT", "reorder"), ("TT", "reorderService"), ("TT", "authority"), ("TT", "Authorization"),
    ("TT", "userlist"), ("TT", "superusers"), ("OB", "cartography"), ("OB", "Charges"),
    ("OB", "converter"), ("OB", "checkoutservicex"), ("OB", "frontends"), ("OB", "redis"),
    ("OB", "the cart is empty"),
])
def test_word_substrings_are_not_rewritten(rw, s, src):
    assert rw[s].text(src) == src


def test_whole_token_behaviour_is_kept(rw):
    ob = rw["OB"]
    n = _e(rw, "OB", "checkoutservice")
    assert ob.text("CHECKOUT_SERVICE_ADDR") == f"{n}_ADDR"
    assert ob.text("NewCheckoutServiceClient") == f"New{camel(n)}Client"
    assert ob.text("checkout-service") == n
    assert rw["TT"].text("ts-order-other-service") == _e(rw, "TT", "ts-order-other-service")


@pytest.mark.parametrize("s, src", [
    ("OB", "var frontendServer = 1; cs.chargeCard(fe.convertCurrency(x))"),
    ("TT", "class OrderServiceImpl implements OrderService { AuthDto a; getAllUsers(); }"),
    ("TT", "package adminuser.service.impl; import inside_payment.service.InsidePaymentService;"),
    ("TT", "String u = USER_SERVICE_IP_URI + \"/travel-service\"; Food-Service"),
])
def test_rewritten_identifiers_pass_the_extended_gate(rw, kgs, s, src):
    assert _gate_hits(src, kgs[s], s)                       # the original leaks
    out = rw[s].text(src)
    assert _gate_hits(out, kgs[s], s) == [], out


@pytest.mark.parametrize("s", ["OB", "TT"])
def test_idempotent_and_deterministic(rw, kgs, s):
    src = ("frontendServer OrderServiceImpl getAllUsers USER_SERVICE_IP_URI order.service "
           "TsOrderServiceImpl AuthDto chargeCard convertCurrency hipstershop.CartService")
    once = rw[s].text(src)
    assert rw[s].text(once) == once
    assert Rewriter(build_map(kgs[s], s)).text(src) == once


def test_styles():
    assert _styled("route-21", "OrderService") == "Route21"
    assert _styled("route-21", "orderService") == "route21"
    assert _styled("route-21", "ORDER_SERVICE") == "ROUTE_21"
    assert _styled("route-21", "order.service") == "route-21"
    assert _styled("route-21", "Order-Service") == "Route-21"


def test_tokens_joining_to_the_same_key_must_agree():
    rmap = RenameMap("OB", {"CartService": "svc-01", "cartservice": "svc-02"}, {}, {})
    with pytest.raises(ValueError, match="cartservice"):
        Rewriter(rmap)
