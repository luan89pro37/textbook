# Architecture

## Purpose

`textbook` (Edu Platform) is the main backend for curriculum metadata, search, knowledge graph sync, and RAG query. Layout follows [gemini-pdf-pipeline-service](https://github.com) conventions: FastAPI `app/` package at repo root, flat `api/routes_*.py` modules, domain `models/`, and `services/`.

## Components

- **FastAPI API** (`app/`): CRUD for class/subject/topic/lesson/chunk/keyword, file proxy, Neo4j KG, PG→Neo sync, search, RAG query.
- **PostgreSQL + pgvector**: primary relational store and search vectors.
- **Neo4j**: knowledge graph mirror of PG entities.
- **MongoDB**: document mirror for lessons/assets (upload flow).
- **MinIO**: PDF/object storage.
- **Frontend** (`frontend/`): Vite React admin UI.

## Layout

```text
textbook/
  app/
    main.py
    api/
      routes_health.py
      routes_classes.py
      routes_subject.py
      ...
    core/
      config.py
      database.py
      logging.py
      paths.py
    models/
      class_models.py
      subject_models.py
      ...
    services/
  frontend/
  Database/
    postgres/
    neo4j/
  docs/
  docker-compose.yml
  requirements.txt
```

## Data flow (query/search)

```text
Client -> POST /api/query
  -> search_service (PostgreSQL + Neo4j)
  -> rag_service -> ai_service (Gemini)
  -> answer + citations
```

## PDF pipeline integration

-`textbook` proxies `gemini-pdf-pipeline-service` for selected API paths (`/api/jobs`, `/api/search/topic-probe`). The React UI in `frontend/src/` is aligned with that service (upload → review topics → lessons → chunks → bundle).

- `app/services/pipeline_client.py` — httpx client to pipeline (:8100)
- `app/services/pipeline_proxy.py` — transparent HTTP forward (PDF preview streams included)
- `app/api/routes_pipeline_proxy.py` — `/api/jobs/*` proxy + Edu-only routes
- `app/api/routes_pipeline.py` — legacy `/api/pipeline/*` + import Postgres helpers
- `app/services/pipeline_import_service.py` — approved bundle → PostgreSQL

```text
Browser (:5173) → FastAPI (:8000) /api/jobs/* → pipeline (:8100)
  → POST /api/jobs/{id}/import-postgres (Edu only) → PostgreSQL → optional Neo4j sync
```

## Out of scope

- Embedded pipeline code (stays in `gemini-pdf-pipeline-service`)
- Production auth/worker queues
