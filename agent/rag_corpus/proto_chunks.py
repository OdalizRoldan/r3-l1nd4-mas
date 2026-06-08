"""Parse demo.proto into chunks at three granularities:

  1. per-service summary  (artifact_type=proto)         — overview of a service's RPCs
  2. per-RPC method       (artifact_type=proto_rpc)      — one chunk per gRPC method
  3. domain message types (artifact_type=proto_message)  — curated business messages

The finer granularity (per-RPC, per-message) makes specific methods like
PaymentService.Charge or schema-bearing messages like CreditCardInfo
individually retrievable, without adding information beyond demo.proto itself.
"""

import re
import sys

from .chunk import Chunk, PROTO_FILE

_SERVICE_RE = re.compile(r'service\s+(\w+)\s*\{([^}]+)\}', re.DOTALL)
_RPC_RE     = re.compile(r'rpc\s+(\w+)\s*\((\w+)\)\s*returns\s*\((\w+)\)')
_MSG_RE     = re.compile(r'message\s+(\w+)\s*\{([^}]+)\}', re.DOTALL)
_FIELD_RE   = re.compile(r'(?:repeated\s+)?(\w+)\s+(\w+)\s*=\s*\d+')

# Curated domain messages worth their own retrievable chunk (skip trivial wrappers
# like Empty or single-id request envelopes).
_DOMAIN_MSGS = [
    "Money", "Address", "CreditCardInfo", "CartItem", "Cart", "OrderItem",
    "OrderResult", "Product", "Ad", "ChargeRequest", "ChargeResponse",
    "GetQuoteResponse", "ShipOrderResponse",
]


def _parse_messages(text: str) -> dict[str, list[tuple[str, str]]]:
    messages = {}
    for m in _MSG_RE.finditer(text):
        body = m.group(2)
        messages[m.group(1)] = [(f.group(2), f.group(1)) for f in _FIELD_RE.finditer(body)]
    return messages


def _fields_str(messages: dict, msg_name: str, limit: int = 8) -> str:
    fields = messages.get(msg_name, [])
    if not fields:
        return "(empty)"
    return ", ".join(f"{n}:{t}" for n, t in fields[:limit])


def _format_service_chunk(svc_name: str, svc_body: str, messages: dict) -> Chunk | None:
    methods, msg_types_used = [], set()
    for rpc in _RPC_RE.finditer(svc_body):
        meth, req, resp = rpc.group(1), rpc.group(2), rpc.group(3)
        msg_types_used.update([req, resp])
        methods.append(
            f"  rpc {meth}({req}) -> {resp}\n"
            f"    Request:  {_fields_str(messages, req, 6)}\n"
            f"    Response: {_fields_str(messages, resp, 6)}"
        )

    if not methods:
        return None

    msg_detail_lines = [
        f"  {m}: {{{_fields_str(messages, m)}}}"
        for m in sorted(msg_types_used) if messages.get(m)
    ]

    text = (
        f"gRPC Service: {svc_name}\n"
        f"Protocol: gRPC / Protocol Buffers\n"
        f"RPC Methods ({len(methods)}):\n"
        + "\n".join(methods)
        + ("\n\nMessage types:\n" + "\n".join(msg_detail_lines) if msg_detail_lines else "")
    )
    return Chunk(
        id=f"proto_{svc_name.lower()}",
        text=text,
        metadata={"service": svc_name.lower(), "artifact_type": "proto", "source": "demo.proto"},
    )


def _rpc_method_chunks(svc_name: str, svc_body: str, messages: dict) -> list[Chunk]:
    chunks = []
    for rpc in _RPC_RE.finditer(svc_body):
        meth, req, resp = rpc.group(1), rpc.group(2), rpc.group(3)
        text = (
            f"gRPC method: {svc_name}.{meth}\n"
            f"Exposed by service: {svc_name} (gRPC / Protocol Buffers)\n"
            f"Signature: rpc {meth}({req}) returns ({resp})\n"
            f"Request  {req}:  {{{_fields_str(messages, req)}}}\n"
            f"Response {resp}: {{{_fields_str(messages, resp)}}}"
        )
        chunks.append(Chunk(
            id=f"proto_rpc_{svc_name.lower()}_{meth.lower()}",
            text=text,
            metadata={
                "service": svc_name.lower(),
                "artifact_type": "proto_rpc",
                "rpc_method": meth,
                "source": "demo.proto",
            },
        ))
    return chunks


def _domain_message_chunks(messages: dict) -> list[Chunk]:
    chunks = []
    for name in _DOMAIN_MSGS:
        fields = messages.get(name)
        if not fields:
            continue
        fstr = ", ".join(f"{n}:{t}" for n, t in fields)
        chunks.append(Chunk(
            id=f"proto_msg_{name.lower()}",
            text=f"Protobuf message type: {name}\nFields: {{{fstr}}}",
            metadata={"service": "all", "artifact_type": "proto_message", "source": "demo.proto"},
        ))
    return chunks


def parse_proto_chunks() -> list[Chunk]:
    if not PROTO_FILE.exists():
        print(f"[WARN] {PROTO_FILE} not found", file=sys.stderr)
        return []

    text       = PROTO_FILE.read_text(encoding="utf-8")
    messages   = _parse_messages(text)
    # Strip empty rpc bodies {} so the service-block regex can capture all methods
    text_clean = re.sub(r'\s*\{\s*\}', '', text)

    chunks: list[Chunk] = []
    for m in _SERVICE_RE.finditer(text_clean):
        svc_name, svc_body = m.group(1), m.group(2)
        summary = _format_service_chunk(svc_name, svc_body, messages)
        if summary is None:
            continue
        chunks.append(summary)
        chunks.extend(_rpc_method_chunks(svc_name, svc_body, messages))

    chunks.extend(_domain_message_chunks(messages))
    return chunks
