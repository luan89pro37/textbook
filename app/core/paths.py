from pathlib import Path

from app.core.config import PROJECT_ROOT, get_settings


def service_log_root() -> Path:
    return PROJECT_ROOT / get_settings().log_dir
