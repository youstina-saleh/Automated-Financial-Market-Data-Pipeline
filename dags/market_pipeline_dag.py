"""
Automated financial market data pipeline.

start_run -> extract -> validate -> load_raw -> transform -> load_clean -> dq_checks

Every DAG run is recorded in analytics.pipeline_runs.
Team modules are imported inside the tasks so the DAG always parses.
"""
import sys
from contextlib import closing
from datetime import timedelta
from pathlib import Path

import pendulum
from airflow import DAG
from airflow.operators.python import PythonOperator

PROJECT_DIR = Path(__file__).resolve().parent.parent
for folder in (PROJECT_DIR / "dags", PROJECT_DIR, PROJECT_DIR / "ingestion", PROJECT_DIR / "database"):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

from logging_config import get_logger

logger = get_logger()

# first run needs enough history for the 90-day moving average
HISTORY_DAYS = 200


def _connect():
    from load import get_db_connection

    connection = get_db_connection()
    if connection is None:
        raise ConnectionError("could not connect to the database")
    return closing(connection)


def _run_id(context):
    return context["ti"].xcom_pull(task_ids="start_run")


def start_run():
    from load import start_pipeline_run

    with _connect() as connection:
        run_id = start_pipeline_run(connection)

    logger.info("pipeline run %s started", run_id)
    return run_id


def extract():
    from extract import run_extraction, symbols

    results = run_extraction(symbols, outputsize=HISTORY_DAYS)

    failed = sorted(set(symbols) - set(results))
    if failed:
        raise RuntimeError(f"extraction failed for: {', '.join(failed)}")

    rows = sum(len(data["values"]) for data in results.values())
    logger.info("extracted %s rows for %s symbols", rows, len(results))
    return rows


def validate():
    from load import load_raw_json
    from transform import parse_api_payload

    # raises if a payload has a bad status, no rows or no symbol
    for payload in load_raw_json():
        df = parse_api_payload(payload)
        missing = {"trade_date", "open", "high", "low", "close", "volume"} - set(df.columns)
        if missing:
            raise ValueError(f"{payload['meta']['symbol']} is missing: {missing}")

    logger.info("all raw payloads are valid")


def load_raw():
    from load import load_dim_symbol, load_raw_json, load_raw_prices

    with _connect() as connection:
        for payload in load_raw_json():
            load_raw_prices(payload, connection)
            load_dim_symbol(payload, connection)

    logger.info("raw layer loaded")


def transform_to_staging():
    from load import load_raw_json, load_staging_prices, transform_raw_data

    # metrics are calculated on the full saved history, not only the new rows
    with _connect() as connection:
        for payload in load_raw_json():
            load_staging_prices(transform_raw_data(payload), connection)

    logger.info("staging layer loaded")


PRICE_COLUMNS = ["open", "high", "low", "close", "volume"]
METRIC_COLUMNS = [
    "daily_return", "ma_7", "ma_30", "ma_90", "rolling_mean_30",
    "rolling_std_30", "zscore_30", "volatility_30d", "cumulative_return",
    "volume_ma_7", "volume_ma_30", "volume_ratio",
]


def _upsert_from_staging(table, columns):
    names = ", ".join(columns)
    selected = ", ".join(f"s.{c}" for c in columns)
    updates = ", ".join(f"{c} = excluded.{c}" for c in columns)
    return f"""
        insert into {table} (symbol_id, trade_date, {names})
        select d.symbol_id, s.trade_date, {selected}
        from staging.staging_prices s
        join analytics.dim_symbol d on d.symbol = s.symbol
        on conflict (symbol_id, trade_date) do update set {updates}
    """


def load_clean(**context):
    with _connect() as connection:
        # one transaction: prices and metrics are saved together or not at all
        with connection, connection.cursor() as cursor:
            cursor.execute(_upsert_from_staging("analytics.fact_daily_prices", PRICE_COLUMNS))
            loaded = cursor.rowcount
            cursor.execute(_upsert_from_staging("analytics.fact_metrics", METRIC_COLUMNS))
            cursor.execute(
                "update analytics.pipeline_runs "
                "set records_extracted = %s, records_loaded = %s where run_id = %s",
                (context["ti"].xcom_pull(task_ids="extract") or 0, loaded, _run_id(context)),
            )

    logger.info("analytics layer loaded: %s rows", loaded)


def _set_status(run_id, status, error=None):
    with _connect() as connection:
        with connection, connection.cursor() as cursor:
            cursor.execute(
                "update analytics.pipeline_runs "
                "set status = %s, end_time = current_timestamp, error_message = %s "
                "where run_id = %s",
                (status, error, run_id),
            )


def dq_checks(**context):
    from dq_checks import run_all_checks

    # marked before the checks because one of them reads the last run status;
    # if a check fails, on_failure_callback changes it to 'failed'
    _set_status(_run_id(context), "success")

    results = run_all_checks()
    summary = {s: results.count(s) for s in ("PASS", "WARN", "FAIL")}
    logger.info("data quality summary: %s", summary)

    if summary["FAIL"]:
        raise RuntimeError(f"data quality checks failed: {summary}")


def on_failure(context):
    task_id = context["task_instance"].task_id
    error = f"{task_id}: {context.get('exception')}"
    logger.error("pipeline failed at %s", error)

    run_id = _run_id(context)
    if run_id is not None:
        _set_status(run_id, "failed", error)


default_args = {
    "owner": "airflow",
    "retries": 3,
    "retry_delay": timedelta(minutes=2),
    "retry_exponential_backoff": True,
    "execution_timeout": timedelta(minutes=30),
    "on_failure_callback": on_failure,
}

with DAG(
    dag_id="market_pipeline",
    description="Financial market data pipeline",
    default_args=default_args,
    start_date=pendulum.datetime(2026, 12, 1, tz="UTC"),
    schedule="0 22 * * 1-5",  # weekdays, after the US market closes
    catchup=False,
    max_active_runs=1,
    tags=["market-data"],
) as dag:
    steps = [
        PythonOperator(task_id=task_id, python_callable=function)
        for task_id, function in [
            ("start_run", start_run),
            ("extract", extract),
            ("validate", validate),
            ("load_raw", load_raw),
            ("transform", transform_to_staging),
            ("load_clean", load_clean),
            ("dq_checks", dq_checks),
        ]
    ]

    for upstream, downstream in zip(steps, steps[1:]):
        upstream >> downstream
