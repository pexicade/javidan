import logging
from pathlib import Path

def setup_logging():
    log_dir = Path.home() / ".download_manager" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    log_file = log_dir / "dm.log"

    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(log_file, encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    return logging.getLogger("download_manager")