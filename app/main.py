from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import (
    routes_ai_pdf,
    routes_chunk,
    routes_chunk_keyword,
    routes_classes,
    routes_files,
    routes_health,
    routes_keyword,
    routes_kg,
    routes_lesson,
    routes_query,
    routes_search,
    routes_subject,
    routes_sync,
    routes_topic,
    routes_upload,
)

from app.core.config import get_settings
from app.core.database import lifespan
from app.core.logging import configure_logging

configure_logging()

settings = get_settings()

app = FastAPI(
    title=settings.app_name,
    version="1.0.0",
    description="Edu platform API — PostgreSQL, Neo4j, MongoDB, MinIO, RAG query.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "https://persuaded-naturist-sacred.ngrok-free.dev",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(routes_health.router)
app.include_router(routes_classes.router, prefix="/api")
app.include_router(routes_subject.router, prefix="/api")
app.include_router(routes_topic.router, prefix="/api")
app.include_router(routes_lesson.router, prefix="/api")
app.include_router(routes_chunk.router, prefix="/api")
app.include_router(routes_keyword.router, prefix="/api")
app.include_router(routes_chunk_keyword.router, prefix="/api")
app.include_router(routes_upload.router, prefix="/api")
app.include_router(routes_sync.router, prefix="/api")
app.include_router(routes_query.router, prefix="/api")
app.include_router(routes_search.router, prefix="/api")
app.include_router(routes_files.router, prefix="/api")
app.include_router(routes_kg.router, prefix="/api")
app.include_router(routes_ai_pdf.router, prefix="/api")