
import time
import requests
import logging
from pathlib import Path
from config import api_key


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


base_url = "https://api.twelvedata.com/time_series"

required_keys = ["meta", "values"]
required_columns = [
    "datetime", "open", "high", "low", "close", "volume"
]

retry_codes = [429, 500, 502, 503, 504]
max_tries = 4


class APIError(Exception):
    def __init__(self, message, retryable=False):
        super().__init__(message)
        self.retryable = retryable


def check_response(response, data):

    if not isinstance(data, dict):
        raise APIError("response json must be a dictionary")

    if response.status_code != 200:
        raise APIError(
            "http " + str(response.status_code) + ": " +
            str(data.get("message")),
            response.status_code in retry_codes
        )

    if data.get("status") == "error":
        code = data.get("code")

        try:
            retryable = int(code) in [429, 500]
        except (TypeError, ValueError):
            retryable = False

        raise APIError(
            "api error " + str(code) + ": " +
            str(data.get("message")),
            retryable
        )

    for key in required_keys:
        if key not in data:
            raise APIError("missing key: " + key)

    if not isinstance(data["meta"], dict):
        raise APIError("meta must be a dictionary")

    if not isinstance(data["values"], list):
        raise APIError("values must be a list")

    if len(data["values"]) == 0:
        raise APIError("no rows returned")

    for row in data["values"]:

        if not isinstance(row, dict):
            raise APIError("each row must be a dictionary")

        for col in required_columns:
            if col not in row:
                raise APIError("row missing column: " + col)


def get_once(symbol, outputsize, start_date=None):

    logger.info("sending api request for symbol=%s", symbol)

    params = {
        "symbol": symbol,
        "interval": "1day",
        "apikey": api_key
    }

    if start_date:
        params["start_date"] = start_date
    else:
        params["outputsize"] = outputsize

    try:
        response = requests.get(
            base_url,
            params=params,
            timeout=10
        )

    except (
        requests.exceptions.Timeout,
        requests.exceptions.ConnectionError
    ):
        raise APIError("network problem or timeout", True)

    try:
        data = response.json()

    except ValueError:
        raise APIError(
            "response is not valid json",
            response.status_code in retry_codes
        )

    check_response(response, data)

    logger.info(
        "api response validated successfully for symbol=%s",
        symbol
    )

    return data


def fetch_data(symbol, outputsize=5, start_date=None):

    wait = 60

    logger.info("starting data fetch for symbol=%s", symbol)

    for attempt in range(1, max_tries + 1):

        try:
            data = get_once(symbol, outputsize, start_date)

            logger.info(
                "successfully fetched %s rows for symbol=%s",
                len(data["values"]),
                symbol
            )

            return data

        except APIError as e:

            if not e.retryable or attempt == max_tries:
                logger.error(
                    "data fetch failed for symbol=%s: %s",
                    symbol,
                    e
                )
                raise

            logger.warning(
                "attempt %s failed for symbol=%s: %s. "
                "retrying in %s seconds",
                attempt,
                symbol,
                e,
                wait
            )

            time.sleep(wait)
            wait *= 2
