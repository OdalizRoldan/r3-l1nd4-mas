# Exponer el demo al tutor mediante un tunel

Objetivo: darle al tutor una **URL publica temporal** para probar el demo de
Streamlit (modo completo: Grabado + Vivo). El demo corre en tu maquina; un tunel
lo expone a internet mientras tu maquina y los procesos esten encendidos. No es un
deploy 24/7 (para eso seria Streamlit Cloud en modo grabado; ver la conversacion).

`\.streamlit/config.toml` ya quedo configurado para funcionar detras de un tunel
(`enableCORS = false`, `enableXsrfProtection = false`, `address = 127.0.0.1`).

---

## 1. Preparacion (el stack completo, solo para modo Vivo)

El modo **Grabado** (escenarios A-D + figuras) NO necesita backends. El modo
**Vivo** y las consultas libres SI necesitan Memgraph + Ollama + las API keys.
Para ofrecer el demo completo, antes de exponerlo:

```bash
# Memgraph (Bolt :7687 + Lab :3000)
cd infrastructure/memgraph && docker compose up -d && cd ../..

# Ollama (embeddings del RAG). Abre la app de Ollama o:
ollama serve

# .env con las claves (solo para modo Vivo)
#   ANTHROPIC_API_KEY=...   DEEPSEEK_API_KEY=...
```

## 2. Terminal 1 -- levantar el demo

```bash
uv run streamlit run agent/demo_ui.py
```

Queda escuchando en `http://127.0.0.1:8501`. Dejalo corriendo.

## 3. Terminal 2 -- abrir el tunel

Dos opciones. **cloudflared** no necesita cuenta (recomendado para una prueba
puntual); **ngrok** ya esta instalado pero requiere una cuenta gratuita.

### Opcion A -- cloudflared (sin cuenta)

Instalar una vez (elige una):

```bash
scoop install cloudflared
# o:  winget install --id Cloudflare.cloudflared
```

Abrir el tunel:

```bash
cloudflared tunnel --url http://localhost:8501
```

Imprime una URL `https://<algo>.trycloudflare.com`. Esa es la que compartes con
el tutor.

### Opcion B -- ngrok (ya instalado, necesita authtoken gratuito)

Una vez: crear cuenta en https://dashboard.ngrok.com y copiar el authtoken, luego:

```bash
ngrok config add-authtoken <TU_TOKEN>
```

Abrir el tunel:

```bash
ngrok http 8501
```

Muestra una URL `https://<algo>.ngrok-free.app` (la "Forwarding"). Esa se comparte.

## 4. Compartir con el tutor

Envia solo la URL del tunel. Sugerencia: pedirle que empiece por el modo
**Grabado** (instantaneo y sin costo de API).

---

## Advertencia de seguridad (importante)

El tunel expone el demo **sin autenticacion**: cualquiera con la URL puede usarlo,
incluido el modo **Vivo**, que **consume tus API keys de Anthropic y DeepSeek**
(dinero real). Por eso:

- Comparte la URL **solo** con el tutor y por un canal privado.
- Preferentemente pidele usar el modo **Grabado** (sin costo).
- **Cierra el tunel** (Ctrl+C en la Terminal 2) cuando termine la sesion.
- La URL es aleatoria y dificil de adivinar, pero sigue siendo publica mientras el
  tunel este abierto.

## Apagar todo

```bash
# Terminal 2: Ctrl+C (cierra el tunel -- la URL deja de funcionar)
# Terminal 1: Ctrl+C (detiene Streamlit)
cd infrastructure/memgraph && docker compose down && cd ../..   # opcional
```

## Recordatorios operativos

- Solo funciona con tu maquina encendida y las dos terminales activas.
- Si el navegador del tutor se queda "cargando", verifica que solo haya UN proceso
  Streamlit en `:8501` (`netstat -ano | findstr :8501`).
- El modo Vivo tarda ~3-5 min por consulta (3 repeticiones reales, RAG y MAS en
  paralelo); el Grabado es instantaneo.
