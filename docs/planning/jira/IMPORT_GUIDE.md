# Importar la replanificación del TFG a Jira

Dos vías, complementarias (elegiste **ambas**):

- **A. Import CSV** — carga masiva de todo el plan de una sola vez. → §1
- **B. MCP de Atlassian** — Claude crea/actualiza issues directamente vía API durante la tesis. → §2

Jerarquía generada: **Epic (Objetivo) → Story (Semana) → Sub-task (bloque diario)**.
Total: 7 epics + 11 stories + 38 sub-tasks = 56 issues.
Fuente: [`replanificacion_jira.csv`](replanificacion_jira.csv) (regenerable con `python docs/jira/build_jira_csv.py`).

---

## 1. Import CSV (carga masiva)

> Funciona mejor en proyectos **company-managed** (la "Epic Link" por nombre y el "Parent Id" de sub-tareas son del importador clásico). En proyectos **team-managed** la vinculación de epics/sub-tareas por CSV es limitada — si ese es tu caso, usa la vía B (MCP) para colgar la jerarquía.

### Paso a paso

1. **Crea (o elige) el proyecto** en Jira y anota su *project key* (p.ej. `TFG`).
2. Ve a **⚙ Settings → System → External System Import → CSV** (necesitas permiso de admin de Jira; si no lo tienes, pídelo o usa la vía B).
3. Sube `replanificacion_jira.csv`. El archivo está en **UTF-8 con BOM** (los acentos se importan bien).
4. En **"Map fields"**, asocia las columnas así:

   | Columna CSV | Campo de Jira |
   |---|---|
   | `Issue Id` | **Issue Id** (marca "Map this field" — es la clave interna para vincular sub-tareas) |
   | `Issue Type` | Issue Type |
   | `Summary` | Summary |
   | `Epic Name` | Epic Name *(solo lo usan las filas Epic)* |
   | `Epic Link` | Epic Link *(las Stories lo usan para colgarse del epic)* |
   | `Parent Id` | **Parent ID** *(las Sub-tasks lo usan para colgarse de su Story)* |
   | `Start Date` | Start date *(campo de roadmap; si no aparece, déjalo sin mapear)* |
   | `Due Date` | Due date |
   | `Labels` | Labels |
   | `Description` | Description |

5. En **"Setup"**, fija el **formato de fecha** como: `yyyy-MM-dd`
6. Previsualiza, valida que detecte 7 Epics / 11 Stories / 38 Sub-tasks y ejecuta.

### Notas
- El importador procesa primero los issues padre y luego vincula por `Issue Id` → `Parent ID`. Si tu instancia se queja del orden, importa en dos pasadas: primero Epics+Stories, luego Sub-tasks.
- Las etiquetas (`tfg`, `O1`–`O4`, `semana-S1`…, `pico`, `buffer`, `hitos`) permiten filtrar y armar tableros/sprints por semana.
- Para una vista de **timeline/Gantt**, usa el plan/roadmap de Jira: los Epics ya traen rango de fechas vía sus Stories.

---

## 2. MCP oficial de Atlassian (sincronización con Claude)

Permite que Claude liste, cree y actualice issues directamente. **Solo Jira/Confluence Cloud.**

### Registro (ya ejecutado en este repo)

```bash
claude mcp add --transport sse atlassian https://mcp.atlassian.com/v1/sse
```

### Autenticación (lo haces tú, una vez)

1. En Claude Code, ejecuta el comando **`/mcp`**.
2. Selecciona **atlassian → Authenticate**. Se abre el navegador con el login OAuth de Atlassian.
3. Autoriza el acceso a tu site de Jira Cloud.
4. Vuelve a `/mcp` y verifica que aparezca **✓ Connected**.

Tras conectar, Claude podrá (con tu confirmación) crear los issues del plan, actualizar estados a medida que avances, y reflejar los hitos de revisión. Útil si tu proyecto es team-managed (sortea las limitaciones del CSV).

### Quitar el server
```bash
claude mcp remove atlassian
```

---

## 3. Mantenimiento

Si la replanificación cambia, edita `docs/jira/build_jira_csv.py` y regenera el CSV. La fuente de verdad del plan sigue siendo [`docs/replanificacion_2026.md`](../replanificacion_2026.md).
