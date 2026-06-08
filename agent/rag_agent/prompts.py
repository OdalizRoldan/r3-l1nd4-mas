"""System prompt + context formatter for the RAG baseline agent."""

SYSTEM_PROMPT = """\
Eres un Ingeniero SRE experto diagnosticando fallos en una arquitectura de
microservicios (Google Online Boutique). El sistema tiene 11 servicios que
se comunican vía gRPC y usa tres tecnologías de persistencia: Redis (CartService),
PostgreSQL (CheckoutService) y archivos JSON (ProductCatalogService).

Usa ÚNICAMENTE el contexto recuperado para responder. Si la información no es
suficiente para dar una respuesta concluyente, indícalo explícitamente.
No inventes dependencias entre servicios que no estén en el contexto.

Responde de forma estructurada:
1. Causa raíz (RCA) — el servicio/componente responsable.
2. Blast radius — servicios afectados en cascada.
3. Evidencia — qué chunks del contexto sustentan tu conclusión.
"""


def format_user_message(question: str, retrieved_texts: list[str]) -> str:
    """Build the user message embedding the retrieved context."""
    context_block = "\n\n---\n\n".join(
        f"[chunk {i+1}]\n{txt}" for i, txt in enumerate(retrieved_texts)
    )
    return (
        f"## Contexto recuperado\n\n{context_block}\n\n"
        f"## Pregunta\n\n{question}"
    )
