import logging
from logging.handlers import RotatingFileHandler

from backend.config import Settings


def setup_logging(settings: Settings) -> logging.Logger:
    logger = logging.getLogger("ai_customer_service")
    logger.setLevel(logging.INFO)
    logger.propagate = False

    log_path = settings.log_file
    existing_files = {
        getattr(handler, "baseFilename", None)
        for handler in logger.handlers
        if isinstance(handler, RotatingFileHandler)
    }
    if str(log_path) in existing_files:
        return logger

    handler = RotatingFileHandler(
        log_path,
        maxBytes=5 * 1024 * 1024,
        backupCount=5,
        encoding="utf-8",
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s")
    )
    logger.addHandler(handler)
    return logger
