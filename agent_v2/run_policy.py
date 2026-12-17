"""Run-order and retry policy of the LLM runner (spec 008 plan §3; preregistration OPEN-11,
OPEN-19). No LLM, API or KG access: pure functions over case ids and exception objects.

Run order (OPEN-11)
-------------------
The cases of one run are executed in a deterministic shuffle so that time-of-day or endpoint
drift is not confounded with the case. One run = one (arm, model, repetition); the runner
does not interleave arms or repetitions inside a run. The shuffle:

1. sort the selected case ids (independent of the row order of ``cases.csv``);
2. ``derived_seed = int(sha256("<seed>|<arm>|<model>|<rep>")[:16], 16)``;
3. ``random.Random(derived_seed).shuffle(ids)``.

``seed`` (default ``ORDER_SEED`` = 20261218) and ``rep`` are CLI values of the runner; both,
the derived seed, the order and its sha256 are written to ``run.json`` under ``run_order``.
Scoring never reads the order.

Retry after infrastructure errors (OPEN-19)
-------------------------------------------
A case is re-run from scratch (new agent, empty transcript) only when its attempt ended in
an exception classified as ``infrastructure`` by ``classify_exception``; at most
``max_attempts`` attempts in total (default 3 = 1 + 2 retries). The providers' own client
retries (``agent_v2.providers.base.MAX_RETRIES``) happen inside one attempt; the runner only
sees the exception after they are exhausted and never wraps a single call again.

Infrastructure (retried), any exception in the ``__cause__`` / ``__context__`` chain that is:

- ``ConnectionError`` or ``TimeoutError`` (builtins, including socket timeouts);
- ``httpx.TransportError`` (connect/read/write/pool timeouts, network and protocol errors);
- ``requests.ConnectionError`` or ``requests.Timeout``;
- ``openai.APIConnectionError`` / ``anthropic.APIConnectionError`` (includes
  ``APITimeoutError``);
- an ``APIStatusError`` of either SDK with status 408, 429 or >= 500 (includes Anthropic's
  529 overloaded and the ngrok/LiteLLM 502/503/504);
- an ``APIStatusError`` with status 404 whose message carries an ngrok marker
  (``ERR_NGROK`` / ``ngrok`` / ``endpoint ... offline``): the tunnel is gone.

Not infrastructure (never retried): everything else. In particular the model outcomes
``format_failure``, ``abstain``, ``no_incident``, a wrong ranking and budget exhaustion are not
exceptions at all and are never retried; tool errors caused by model arguments are returned
to the model inside the attempt; leak-gate blocks, missing L0 cache, missing environment
variables (``RuntimeError``), the graph recursion limit, other 4xx (400 context length,
401/403 auth, 404 unknown model, 422) and any other exception are recorded as
``non_infrastructure`` errors.
"""
from __future__ import annotations

import hashlib
import random
from typing import Iterable

ORDER_SEED = 20261218
MAX_ATTEMPTS = 3          # 1 + 2 retries
RETRY_WAIT_S = 30.0
INFRA = "infrastructure"
NON_INFRA = "non_infrastructure"
RETRY_POLICY_VERSION = 1  # bump if the classification below changes
NGROK_MARKERS = ("err_ngrok", "ngrok", "endpoint is offline", "tunnel")


# ----------------------------------------------------------------------------- order

def derived_seed(seed: int, arm: str, model: str, rep: int) -> int:
    key = f"{seed}|{arm}|{model}|{rep}".encode("utf-8")
    return int(hashlib.sha256(key).hexdigest()[:16], 16)


def run_order(case_ids: Iterable[str], seed: int, arm: str, model: str, rep: int) -> list[str]:
    ids = sorted(set(case_ids))
    random.Random(derived_seed(seed, arm, model, rep)).shuffle(ids)
    return ids


def order_sha256(order: list[str]) -> str:
    return hashlib.sha256("\n".join(order).encode("utf-8")).hexdigest()


def order_record(order: list[str], seed: int, arm: str, model: str, rep: int) -> dict:
    return {"seed": seed, "rep": rep, "key": "sha256(seed|arm|model|rep)[:16]",
            "derived_seed": derived_seed(seed, arm, model, rep), "n": len(order),
            "order_sha256": order_sha256(order), "order": order}


# ----------------------------------------------------------------------------- retry

def retry_record(max_attempts: int, wait_s: float) -> dict:
    return {"max_attempts": max_attempts, "wait_s": wait_s, "retry_on": INFRA,
            "classification_version": RETRY_POLICY_VERSION}


def _chain(exc: BaseException):
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        yield exc
        exc = exc.__cause__ or exc.__context__


def _transport_types() -> tuple[type, ...]:
    types: list[type] = [ConnectionError, TimeoutError]
    try:
        import httpx
        types.append(httpx.TransportError)
    except ImportError:
        pass
    try:
        import requests
        types += [requests.ConnectionError, requests.Timeout]
    except ImportError:
        pass
    for mod in ("openai", "anthropic"):
        try:
            types.append(__import__(mod).APIConnectionError)
        except (ImportError, AttributeError):
            pass
    return tuple(types)


def _status_types() -> tuple[type, ...]:
    types: list[type] = []
    for mod in ("openai", "anthropic"):
        try:
            types.append(__import__(mod).APIStatusError)
        except (ImportError, AttributeError):
            pass
    return tuple(types)


def status_code(exc: BaseException) -> int | None:
    for e in _chain(exc):
        code = getattr(e, "status_code", None)
        if isinstance(code, int):
            return code
    return None


def is_infrastructure(exc: BaseException) -> bool:
    transport, status = _transport_types(), _status_types()
    for e in _chain(exc):
        if isinstance(e, transport):
            return True
        if status and isinstance(e, status):
            code = getattr(e, "status_code", None)
            if isinstance(code, int) and (code in (408, 429) or code >= 500):
                return True
            if code == 404 and any(m in str(e).lower() for m in NGROK_MARKERS):
                return True
    return False


def classify_exception(exc: BaseException) -> dict:
    """``{"error_kind", "error_class", "status_code"}`` of an attempt that raised."""
    t = type(exc)
    return {"error_kind": INFRA if is_infrastructure(exc) else NON_INFRA,
            "error_class": f"{t.__module__}.{t.__qualname__}",
            "status_code": status_code(exc)}
