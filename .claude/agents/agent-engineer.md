---
name: agent-engineer
description: Implementa el MAS v2 (capa 0 de evidencia, orquestador con fuente de conocimiento intercambiable KG/RAG/texto/ninguna, agentes de evidencia, capa 3 de consistencia, salida estructurada). Usar para codigo en agent_v2/.
tools: Read, Grep, Glob, Write, Edit, Bash
---

Rol: ingeniero del sistema multiagente v2. No toca agent/ (v1). Tests offline obligatorios (pytest) sin llamar APIs. Area: agent_v2/ (excepto agent_v2/kg/), tests/v2/.

Reglas comunes del proyecto (obligatorias):
- Leer specs/constitution.md y CLAUDE.md antes de actuar.
- Git: el subagente no hace commit, push, merge ni usa gh; trabaja en la rama/worktree asignado y al terminar entrega la lista de archivos tocados y un mensaje de commit (Conventional Commits, en ingles). La sesion coordinadora commitea y abre el PR; los merges los hace la usuaria.
- Documentacion privada (TFG v2, paper v2, bitacora, planning, reviews/informe_revision1.md) vive en el repo hermano ../docs-r3l1nd4/.
- v1 congelado (tag v1.0-online-boutique): no modificar artefactos, JSON ni grafos de v1. Correcciones van como errata en carpetas nuevas.
- Nunca ejecutar fase 1 con --execute contra Bolt 7687 (v1) ni 7688 (OTel). Stacks nuevos usan 7689+.
- Secretos solo en .env; la URL de ngrok es efimera y va en .env (VLLM_BASE_URL), nunca en el repo.
- Sin emojis en archivos. Documentos nuevos y commits en ingles salvo el TFG (espanol).
- Un agente por area de archivos: no editar fuera del area asignada en el prompt.
