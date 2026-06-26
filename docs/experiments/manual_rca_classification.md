# Clasificación manual de RCA — baseline RAG (Etapa 2.4)

> Plantilla para la revisión manual que complementa al juez automático (DeepSeek).
> Rellena solo las **dos columnas en negrita**. Para los casos donde las reps
> discrepan (p.ej. S4 = ✓✗✗), clasifica el comportamiento mayoritario y anótalo.

**Criterios** (KPIs Fase 2):
- **Correcto** = causa raíz correcta **y** blast radius completo.
- **Parcial** = causa raíz correcta pero blast radius incompleto/incorrecto → cuenta para *Partial Answer Rate*.
- **Incorrecto** = causa raíz incorrecta o ausente (abstención).

La columna *Auto RC (r1/r2/r3)* es el veredicto del juez por repetición, como referencia.

| ID | Tipo | Causa raíz (ground truth) | Auto RC (r1r2r3) | **RCA manual** | **Blast completo** | Notas |
|---|---|---|---|---|---|---|
| Q1 | benchmark | CheckoutService / Frontend | ✓✓✓ | Parcial | Parcial | falto mencionar un servicio en Blast radius |
| Q2 | benchmark | Frontend → AdService / Frontend → CheckoutService → PaymentService / F | ✗✗✓ | Incorrecto | Incorrecto | Resultados inconsistentes |
| Q3 | benchmark | servicio_owner: CheckoutService / tabla: orders / columna: transaction | ✗✗✗ | Incorrecto | Incorrecto |  |
| Q4 | benchmark | servicio_afectado: CartService / campos_perdidos: [user_id, items] | ✓✓✓ | Correcto | Correcto |  |
| Q5 | benchmark | saltos: 2 / ruta: [Frontend, CheckoutService, PaymentService] | ✗✗✗ | Incorrecto | Incorrecto |  |
| Q6 | benchmark | ProductCatalogService: 3 dependientes / CurrencyService: 2 dependiente | ✓✓✓ | Correcto | Correcto |  |
| Q7 | benchmark | AdService / CurrencyService / EmailService / Frontend / PaymentService | ✗✗✗ | Incorrecto | Incorrecto |  |
| S1 | scenario | CartService cannot connect to redis-cart:6379 — redis-cart pod is down | ✓✓✓ | Correcto | Correcto |  |
| S2 | scenario | CheckoutService OWNS postgres-checkout; CrashLoopBackOff makes DB unav | ✓✓✓ | Correcto | Correcto |  |
| S3 | scenario | ProductCatalogService overloaded — highest fan-in (3 callers: frontend | ✓✓✓ | Correcto | Correcto |  |
| S4 | scenario | PaymentService unavailable (OOMKilled) — CheckoutService.PlaceOrder ca | ✓✗✗ | Incorrecto | Incorrecto | Resultados inconsitentes |
| S5 | scenario | AdService is a stateless leaf node — no other service depends on it, f | ✓✓✓ | Correcto | Correcto |  |

## Conteo (rellenar al terminar)

| Clase | n / 12 | % |
|---|---|---|
| Correcto | 6 | 50% |
| Parcial (Partial Answer Rate) | 1 | 8.3% |
| Incorrecto | 5 | 41.6% |
