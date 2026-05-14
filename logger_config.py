import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path


def setup_logging():
    """Configure logging with rotating file handler and NO console output."""
    log_dir = Path.home() / ".download_manager" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "download_manager.log"

    # Rotating file handler (5 MB per file, keep 5 backups)
    file_handler = RotatingFileHandler(
        log_file, maxBytes=5 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    file_handler.setLevel(logging.INFO)
    file_formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s", datefmt="%Y-%m-%d %H:%M:%S"
    )
    file_handler.setFormatter(file_formatter)

    # Clear any existing handlers
    root_logger = logging.getLogger()
    for handler in root_logger.handlers[:]:
        root_logger.removeHandler(handler)

    root_logger.setLevel(logging.INFO)
    root_logger.addHandler(file_handler)

    # Prevent propagation to root logger for specific loggers
    logging.getLogger("download_manager").propagate = True
    logging.getLogger("httpx").propagate = False
    logging.getLogger("httpcore").propagate = False

    # Silence noisy HTTP libraries
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)


# IMPORTANT: Configure logging BEFORE importing the app
setup_logging()
