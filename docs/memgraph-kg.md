Opción mínima — solo el motor (MAGE)

    docker run -it -p 7687:7687 -p 7444:7444 memgraph/memgraph-mage

    En background (para dejarlo corriendo mientras trabajas)

    docker run -d --name memgraph -p 7687:7687 -p 7444:7444 -p 3000:3000 memgraph/memgraph-platform

    Luego para gestionarlo:
    docker stop memgraph      # detener
    docker start memgraph     # volver a arrancar
    docker rm -f memgraph     # eliminar (recuerda: es in-memory, el grafo se pierde)

    Recordatorio importante del proyecto

    Memgraph es in-memory: cada vez que lo reinicias, el grafo se pierde. Para repoblarlo hay que correr las 3 fases en orden (la Fase 1 hace MATCH (n)
    DETACH DELETE n y reconstruye; 2 y 3 enriquecen con MERGE):

    uv run python agent/phase1_proto_parser.py --execute
    uv run python agent/phase2_manifest_parser.py --execute
    uv run python agent/phase3_db_schema_extractor.py --execute

    Para ejecutar Cypher necesitas el driver: uv add neo4j (o pip install neo4j) si aún no está en el entorno.

    Verifica que esté escuchando con:
    docker ps
    Test-NetConnection -ComputerName localhost -Port 7687

    (Nota: no puedo verificar qué imagen tienes localmente ni si Docker está corriendo — estos son los comandos estándar según la config del repo; si usas
    una instalación nativa de Memgraph en vez de Docker, el arranque sería distinto.)