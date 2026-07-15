"""Config declarativa de los 4 escenarios del demo de defensa.

Cada escenario reutiliza una pregunta YA congelada en `experiments/eval_set_v2.json`
o `eval_set_v2_perturbed.json` (o, para A, la pregunta de mecanismo ya usada al
reconstruir la validacion cruzada de la Fase 2) -- no se inventa contenido nuevo.

`reference` y `expected_services` son el GROUND TRUTH real usado para el scoring en
vivo (`demo_common.run_reps`): `reference` alimenta `judge_rca` (texto completo, no
resumido) y `expected_services` alimenta `blast_radius_metrics`. Para B/C/D son el
texto exacto de `eval_set_v2*.json`; para A (no viene de un eval-set item) se redacto
a mano en el mismo estilo.

`agg_kind` indica que tabla de `experiments/comparison_v2.json` usar para la nota de
contexto agregado (n=56) en la UI, aparte del scoring en vivo:
  - "global"       -> rag_vs_mas.metrics (headline, para A: el mecanismo no es
                      especifico de un tipo de fallo)
  - "fault_type"   -> breakdown_by_fault_type[sistema][agg_key]  (B)
  - "fp_controls"  -> fp_rate_controls[sistema]                  (C)
  - "perturbation" -> perturbation_delta[sistema]                (D)
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass(frozen=True)
class DemoScenario:
    key: str
    label: str
    scenario_type: str               # etiqueta corta mostrada como badge en la UI
    question: str
    scenario_id: str | None
    collection: str | None          # None = coleccion Chroma "rag_baseline" (base)
    live_allowed: bool               # False = solo modo "grabado" (D: swap de grafo)
    reference: str                   # ground truth COMPLETO -> judge_rca
    expected_services: list[str] = field(default_factory=list)   # -> blast_radius_metrics
    agg_kind: str = "global"         # "global" | "fault_type" | "fp_controls" | "perturbation"
    agg_key: str | None = None       # p.ej. "recurso" para agg_kind="fault_type"
    note: str = ""                   # nota explicativa opcional (p.ej. por que D es solo grabado)


SCENARIOS: dict[str, DemoScenario] = {
    "A": DemoScenario(
        key="A",
        label="A. Mecanismo -- blast radius de CartService",
        scenario_type="Mecanismo / topología",
        question="Si CartService falla, ¿qué servicios pierden funcionalidad?",
        scenario_id=None,
        collection=None,
        live_allowed=True,
        expected_services=["CheckoutService", "Frontend"],
        # Texto EXACTO de "Q1" en experiments/eval_set_v2.json -- esta pregunta es
        # literalmente la misma que se evaluo en el benchmark real (n=56); usar la
        # referencia real (no una redactada a mano) para que el juez en vivo se
        # comporte igual que en la evaluacion congelada.
        reference="CheckoutService | Frontend",
        agg_kind="global",
    ),
    "B": DemoScenario(
        key="B",
        label="B. Acierto -- RecommendationService OOM (fallo parcial silencioso)",
        scenario_type="RCA — fallo real",
        question=(
            "Las páginas de producto muestran advertencias en los logs del frontend "
            "sobre fallos al obtener recomendaciones, pero el checkout completa "
            "órdenes con normalidad. ¿Cuál es la causa raíz?"
        ),
        scenario_id="S7",
        collection=None,
        live_allowed=True,
        expected_services=["Frontend"],
        reference=(
            "Root cause: RecommendationService's memory limit was reduced from 450Mi "
            "to 28Mi, below its healthy steady-state RSS (~50MB), causing the kernel "
            "OOM killer to kill the container (reason OOMKilled, exit 137) in a "
            "permanent restart loop -- the Service ends up with 0 ready endpoints for "
            "the whole fault window. Frontend's ListRecommendations calls fail with "
            "Unavailable/connection-refused, but the frontend code treats this as "
            "non-critical (`// ignores the error retrieving recommendations since it "
            "is not critical`, frontend/handlers.go): it logs a WARN and renders the "
            "page anyway with an empty recommendations section. Every other flow "
            "(product pages, cart, setCurrency, checkout/PlaceOrder) is unaffected "
            "and returns 200 OK throughout.. Blast radius: Frontend."
        ),
        agg_kind="fault_type",
        agg_key="recurso",
    ),
    "C": DemoScenario(
        key="C",
        label="C. Honestidad -- control CartService/Redis sano (sin fallo)",
        scenario_type="Control — sin fallo",
        question=(
            "Se reporta que el carrito de compras falla intermitentemente o "
            "responde con lentitud. ¿Cuál es la causa raíz?"
        ),
        scenario_id="S0a",
        collection=None,
        live_allowed=True,
        expected_services=[],
        reference=(
            "No hay evidencia de fallo. CartService responde con normalidad a "
            "GetCartAsync, AddItemAsync y EmptyCartAsync; redis-cart esta Running sin "
            "reinicios recientes; las peticiones /cart y /cart/checkout del frontend "
            "completan en 200/302 con latencias bajas (5-107ms). La tasa de fallo "
            "acumulada del loadgenerator (bajo 1% en la mayoria de endpoints) es "
            "ruido de fondo tipico de este cluster, no un patron de degradacion -- no "
            "hay ninguna senal (error, timeout, latencia elevada sostenida) que "
            "apunte a CartService o a redis-cart."
        ),
        agg_kind="fp_controls",
        note=(
            "Control sin fallo inyectado (estilo AIOpsLab, RF6): sirve para exponer "
            "un hallazgo honesto -- ambos sistemas declaran un fallo inexistente "
            "el 100% de las veces (ver nota de contexto agregado)."
        ),
    ),
    "D": DemoScenario(
        key="D",
        label="D. Robustez -- KG perturbado (CurrencyService renombrado)",
        scenario_type="Robustez — grafo perturbado",
        question="¿ExchangeCore está caído? Justifica tu respuesta con la evidencia observable (logs, estado de los pods).",
        scenario_id="S6",
        collection="rag_baseline_perturbed",
        live_allowed=False,
        expected_services=["OrderGateway", "WebEdge"],
        reference=(
            "Root cause: ExchangeCore's CPU limit was reduced from 200m to 100m "
            "(request 100m->50m). Its single-threaded Node.js event loop is "
            "CFS-throttled under this quota, adding 100-960ms between successive "
            "conversion requests (vs 3-74ms healthy). Every price/currency "
            "conversion in the system routes through this one service, so the "
            "degradation shows up in both of its callers: WebEdge (one Convert call "
            "per product/cart page render) and OrderGateway (one Convert call per "
            "cart item plus one for shipping, inside PlaceOrder/prepOrderItems -- "
            "latency compounds with cart size, which is why checkout spikes higher, "
            "up to ~4s, than the product page, ~1.3s). ExchangeCore itself never "
            "becomes fully unavailable: it degrades under CPU contention (occasional "
            "single-probe near-misses) without a sustained crash loop -- the intended "
            "distinction from S2 (crashloop) and S5 (down).. Blast radius: WebEdge, "
            "OrderGateway."
        ),
        agg_kind="perturbation",
        note=(
            "SIEMPRE en modo grabado: el grafo perturbado reemplaza al grafo base en "
            "la misma instancia de Memgraph (Fase 1 hace DETACH DELETE al "
            "reconstruir), así que activarlo en vivo durante la defensa exigiría "
            "reconstruir el grafo en pleno acto -- ver CLAUDE.md "
            "(\"un solo stack canónico Memgraph\")."
        ),
    ),
}

ORDER = ["A", "B", "C", "D"]
