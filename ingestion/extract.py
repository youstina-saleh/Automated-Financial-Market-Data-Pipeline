
import logging
from pathlib import Path

from api_client import fetch_data, APIError
from data_storage import save_raw_data, get_latest_date
from checkpoint import load_checkpoint, update_checkpoint


log_dir = Path(__file__).resolve().parent.parent / "logs"
log_dir.mkdir(parents=True, exist_ok=True)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

if not logger.handlers:
    file_handler = logging.FileHandler(
        log_dir / "ingestion.log",
        encoding="utf-8"
    )

    formatter = logging.Formatter(
        "%(asctime)s - %(levelname)s - %(message)s"
    )

    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)


symbols = ["AAPL", "MSFT", "GOOGL", "NVDA", "AMZN"]


def run_extraction(symbols, outputsize=5):

    checkpoints = load_checkpoint()
    results = {}

    logger.info("starting market data extraction")

    for symbol in symbols:

        try:
            last_date = checkpoints.get(symbol)

            logger.info(
                "starting extraction for symbol=%s, last_date=%s",
                symbol,
                last_date
            )

            # Fetch data from API
            data = fetch_data(
                symbol,
                outputsize=outputsize,
                start_date=last_date
            )

            # Save raw data
            file_path = save_raw_data(symbol, data)

            # Get latest saved date
            latest_date = get_latest_date(symbol)

            # Update checkpoint after successful save
            update_checkpoint(symbol, latest_date)

            results[symbol] = data

            logger.info(
                "extraction completed for symbol=%s, rows=%s, "
                "latest_date=%s, file=%s",
                symbol,
                len(data["values"]),
                latest_date,
                file_path
            )

        except APIError as e:

            logger.error(
                "API extraction failed for symbol=%s: %s",
                symbol,
                e
            )

        except Exception:

            logger.exception(
                "saving or checkpoint update failed for symbol=%s",
                symbol
            )

    logger.info(
        "market data extraction completed. successful stocks=%s "
        "out of %s",
        len(results),
        len(symbols)
    )

    return results


if __name__ == "__main__":

    results = run_extraction(symbols)

    print("Extraction completed.")
    print("Successfully processed stocks:", list(results.keys()))
