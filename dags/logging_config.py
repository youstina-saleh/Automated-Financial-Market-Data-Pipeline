"""Unified logging for the pipeline: Airflow task logs + logs/pipeline.log."""
import logging
from pathlib import Path

LOG_FILE = Path(__file__).resolve().parent.parent / "logs" / "pipeline.log"


def get_logger(name="market_pipeline"):
    logger = logging.getLogger(name)
    logger.setLevel(logging.INFO)

    if not logger.handlers:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        handler = logging.FileHandler(LOG_FILE, encoding="utf-8")
        handler.setFormatter(
            logging.Formatter("%(asctime)s - %(name)s - %(levelname)s - %(message)s")
        )
        logger.addHandler(handler)

    return logger
