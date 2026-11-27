# Spec — 006 · Charla AWS Student Community Day: MAS-KG sobre Amazon Bedrock

> **QUE** y **POR QUE** — sin el COMO (`plan.md`). Gobernado por
> `specs/constitution.md`. No toca el extractor, la Capa 3, el benchmark ni los
> artefactos congelados. El KG de Online Boutique (73 nodos / 85 aristas) queda
> intacto. Estado: cerrado; charla dada el 10-10-26. Pendiente solo AWS-006
> (Bedrock real, bloqueado por cuota de cuenta).

## Contexto

- **Evento:** AWS Student Community Day Cochabamba, sabado 10-10-2026, UPB.
- **Titulo:** *Agentes que no alucinan tu infraestructura*.
- **Formato:** Technical Talk, 40 min, nivel intermedio, espanol, presencial.
- **Publico:** estudiantes y profesionales de informatica.
- **Requisitos pedidos:** proyector HDMI, internet para demo en vivo (con video
  de respaldo), microfono de solapa.

## Proposito (POR QUE)

La charla expone el aporte de la tesis (KG determinista como sustrato de hechos
para un sistema multi-agente de RCA) ante un publico de AWS. Para que la parte
"sobre AWS" no sea solo un diagrama, el sistema tiene que poder correr con modelos
servidos por **Amazon Bedrock** cambiando unicamente el cliente LLM, y la charla
tiene que poder mostrar que pasa al cambiar de modelo.

## Promesas de la descripcion aceptada y como se cubren

| # | Promesa | Cobertura |
|---|---|---|
| 1 | Por que el RAG vectorial sufre *dependency blindness* | Slides + caso S4 (el RAG culpa a `redis-cart`) |
| 2 | KG determinista desde protos, K8s y esquemas | Slides + figura del grafo |
| 3 | Expertos colaborando via working memory | Demo / traza de una ejecucion |
| 4 | Capa 3 rechazando hipotesis imposibles | Demo determinista: `redis-cart` REJECTED en S4 |
| 5 | Implementacion sobre Bedrock (y Neptune Analytics) | Provider `bedrock` en la fabrica de LLM; Neptune solo como mapeo / spike acotado |
| 6 | Que cambio al migrar | Lecciones reales (ver `plan.md` §5) |
| 7 | Que pasa al cambiar de modelo | Mini-replica de 5 consultas con 3 modelos |
| 8 | Resultados vs RAG vectorial | Numeros congelados del repo (no los del paper) + mini-replica rotulada |
| 9 | Patrones para reducir alucinaciones | Slide de cierre |

## Requisitos funcionales

- **RF1 — Provider Bedrock.** Todo agente (MAS y RAG) puede correr sobre Bedrock
  via `ChatBedrockConverse`, eligiendo el modelo solo por `modelId`, sin tocar el
  grafo LangGraph, las tools ni el conteo de tokens. Credenciales por la cadena
  estandar de AWS, nunca en el repo.
- **RF2 — Mini-replica parametrizable.** Un script corre el MAS completo sobre 5
  consultas fijas (una RCA por categoria de fallo + un control sano), 1 rep, con
  provider/modelo por CLI, y guarda metricas por consulta en CSV y detalle en JSON.
- **RF3 — Demo determinista de la Capa 3.** Un script muestra veredictos
  CONFIRMED/REJECTED sin LLM, para que la demo no dependa de red ni de cuotas.

## Requisitos no funcionales

- **RNF1 — Artefactos congelados intactos.** Ninguna salida nueva escribe sobre
  `experiments/mas_results*.json` ni `rag_baseline_results*.json`.
- **RNF2 — Honestidad de cifras.** Los numeros del paper enviado a KGSWC no
  coinciden con los JSON congelados (`docs/informe_revision1.md` §2). En la charla
  solo se usan cifras del repo, cada una con su fuente. La mini-replica se presenta
  como observacion (n=5 x 1), nunca mezclada con el benchmark (56 x 3).
- **RNF3 — Credenciales fuera del repo y de las slides.**
- **RNF4 — Demo con respaldo.** Toda demo en vivo tiene video de respaldo.

## Criterios de aceptacion

- **CA1:** `--provider bedrock --model <id>` construye el cliente Bedrock y una
  llamada real devuelve tokens (bloqueado por cuota de cuenta, ver `tasks.md`).
- **CA2:** la mini-replica produce un CSV por modelo para al menos 2 modelos.
- **CA3:** la demo de la Capa 3 imprime REJECTED para `redis-cart` y CONFIRMED
  para `PaymentService` en S4.
- **CA4:** el codigo de la charla queda congelado en el tag `v1.1-aws-talk`.

## Fuera de alcance

- Portar las plantillas de la Capa 0 a Neptune / test de paridad completo.
- AgentCore Runtime, EKS, Bedrock Knowledge Bases.
- Migrar el orquestador a Strands Agents (cambiaria el sistema evaluado; queda
  como roadmap).
- Cambios al extractor, a la Capa 3 o al benchmark; repetir el benchmark completo.
