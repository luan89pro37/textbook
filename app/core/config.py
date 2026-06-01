import os
import warnings
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from dotenv import load_dotenv

PROJECT_ROOT = Path(__file__).resolve().parents[2]
ENV_PATH = PROJECT_ROOT / ".env"

load_dotenv(ENV_PATH)


_DEV_SECRET_KEY = "dev-only-insecure-secret-change-in-production"


def _resolve_secret_key() -> str:
    key = os.getenv("SECRET_KEY", "").strip()
    if key:
        return key
    app_env = os.getenv("APP_ENV", "development").strip().lower()
    if app_env in {"development", "dev", "local", "test"}:
        warnings.warn(
            "SECRET_KEY is not set; using development-only default. "
            "Set SECRET_KEY in .env for production (e.g. python -c \"import secrets; print(secrets.token_hex(32))\").",
            stacklevel=2,
        )
        return _DEV_SECRET_KEY
    raise RuntimeError(
        "SECRET_KEY is required when APP_ENV is not development. "
        "Generate one: python -c \"import secrets; print(secrets.token_hex(32))\""
    )


@dataclass(frozen=True)
class Settings:
    app_name: str
    app_env: str
    app_host: str
    app_port: int
    log_dir: Path
    secret_key: str

    postgres_host: str
    postgres_port: int
    postgres_db: str
    postgres_user: str
    postgres_password: str

    mongo_uri: str
    mongo_db: str

    neo4j_uri: str
    neo4j_user: str
    neo4j_password: str

    minio_endpoint: str
    minio_root_user: str
    minio_root_password: str
    minio_bucket: str
    minio_secure: bool

    gemini_api_key: str
    gemini_model: str

    ai_pdf_upload_dir: Path
    ai_pdf_workspace_dir: Path
    ai_pdf_output_dir: Path
    ai_pdf_topic_max_pages: int

    pipeline_service_url: str
    pipeline_timeout_seconds: float
    pipeline_poll_interval_seconds: float
    pipeline_max_stage_wait_seconds: float


@lru_cache
def get_settings() -> Settings:
    mongo_user = os.getenv("MONGO_USER", "mongo_admin")
    mongo_pass = os.getenv("MONGO_PASS", "mongo_pass")
    mongo_host = os.getenv("MONGO_HOST", "localhost")
    mongo_port = os.getenv("MONGO_PORT", "27017")

    minio_root_user = os.getenv("MINIO_ROOT_USER") or os.getenv("MINIO_ACCESS_KEY", "minioadmin")
    minio_root_password = os.getenv("MINIO_ROOT_PASSWORD") or os.getenv("MINIO_SECRET_KEY", "minioadmin")

    return Settings(
        app_name=os.getenv("APP_NAME", "edu-platform-api"),
        app_env=os.getenv("APP_ENV", "development"),
        app_host=os.getenv("APP_HOST", "0.0.0.0"),
        app_port=int(os.getenv("APP_PORT", "8000")),
        log_dir=Path(os.getenv("LOG_DIR", "./logs")),
        secret_key=_resolve_secret_key(),
        postgres_host=os.getenv("POSTGRES_HOST", "localhost"),
        postgres_port=int(os.getenv("POSTGRES_PORT", "5432")),
        postgres_db=os.getenv("POSTGRES_DB", "edu_db"),
        postgres_user=os.getenv("POSTGRES_USER", "edu_user"),
        postgres_password=os.getenv("POSTGRES_PASSWORD", "edu_pass"),
        mongo_uri=os.getenv(
            "MONGO_URI",
            f"mongodb://{mongo_user}:{mongo_pass}@{mongo_host}:{mongo_port}",
        ),
        mongo_db=os.getenv("MONGO_DB", "edu_mongo"),
        neo4j_uri=os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        neo4j_user=os.getenv("NEO4J_USER", "neo4j"),
        neo4j_password=os.getenv("NEO4J_PASSWORD", "password"),
        minio_endpoint=os.getenv("MINIO_ENDPOINT", "localhost:9000"),
        minio_root_user=minio_root_user,
        minio_root_password=minio_root_password,
        minio_bucket=os.getenv("MINIO_BUCKET", "data-edu"),
        minio_secure=os.getenv("MINIO_SECURE", "false").lower() in {"1", "true", "yes", "on"},
        gemini_api_key=os.getenv("GEMINI_API_KEY", ""),
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
        ai_pdf_upload_dir=Path(os.getenv("AI_PDF_UPLOAD_DIR", "uploads/ai-pdf")),
        ai_pdf_workspace_dir=Path(os.getenv("AI_PDF_WORKSPACE_DIR", "workspace/ai-pdf")),
        ai_pdf_output_dir=Path(os.getenv("AI_PDF_OUTPUT_DIR", "output/ai-pdf")),
        ai_pdf_topic_max_pages=int(os.getenv("AI_PDF_TOPIC_MAX_PAGES", "30")),
        pipeline_service_url=os.getenv("PIPELINE_SERVICE_URL", "http://localhost:8100").rstrip("/"),
        pipeline_timeout_seconds=float(os.getenv("PIPELINE_TIMEOUT_SECONDS", "120")),
        pipeline_poll_interval_seconds=float(os.getenv("PIPELINE_POLL_INTERVAL_SECONDS", "5")),
        pipeline_max_stage_wait_seconds=float(os.getenv("PIPELINE_MAX_STAGE_WAIT_SECONDS", "1800")),
    )


# Legacy singleton used by older modules during migration.
settings = get_settings()
