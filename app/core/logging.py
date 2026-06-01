import logging
from pathlib import Path


def configure_logging() -> None:
    from app.core.paths import service_log_root

    log_root = service_log_root()
    log_root.mkdir(parents=True, exist_ok=True)
    log_file = log_root / "service.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s [%(name)s] %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(log_file, encoding="utf-8"),
        ],
        force=True,
    )


def append_service_log(log_path: Path, message: str) -> None:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with log_path.open("a", encoding="utf-8") as file:
        file.write(message.rstrip() + "\n")
