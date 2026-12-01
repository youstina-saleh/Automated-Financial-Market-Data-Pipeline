import json
import os
import sys
from pathlib import Path

import pandas as pd
import psycopg2
from dotenv import load_dotenv

load_dotenv()

project_dir = Path(__file__).resolve().parent.parent
data_dir = project_dir / "data"

sys.path.insert(0, str(project_dir))

from transform import parse_api_payload, transform

def get_db_connection():
    try:
        connection = psycopg2.connect(
            host=os.getenv("DB_HOST"),
            port=os.getenv("DB_PORT"),
            database=os.getenv("DB_NAME"),
            user=os.getenv("DB_USER"),
            password=os.getenv("DB_PASSWORD")
        )

        print("Database connected successfully!")
        return connection

    except psycopg2.Error as error:
        print(f"Database connection failed: {error}")
        return None


def load_raw_json():
    data_dir = project_dir / "data" / "raw"

    data = []

    for file_path in data_dir.glob("*.json"):
        try:
            with open(file_path, "r", encoding="utf-8") as file:
                payload = json.load(file)

            data.append(payload)

        except (FileNotFoundError, json.JSONDecodeError) as error:
            print(f"Error reading {file_path.name}: {error}")
            raise

    if not data:
        raise FileNotFoundError("No JSON files found in data/raw")

    print(f"Successfully loaded {len(data)} stock files.")

    return data


def transform_raw_data(data):
    try:
        df = parse_api_payload(data)
        transformed_df = transform(df)

        print("Data transformed successfully!")
        print(f"Number of transformed records: {len(transformed_df)}")

        return transformed_df

    except Exception as error:
        print(f"Error transforming data: {error}")
        raise

def load_raw_prices(data, connection):
    symbol = data["meta"]["symbol"]
    values = data["values"]

    rows = [
        (
            symbol,
            row["datetime"],
            row["open"],
            row["high"],
            row["low"],
            row["close"],
            row["volume"]
        )
        for row in values
    ]

    query = """
        insert into raw.raw_prices (
            symbol, trade_date, open, high, low, close, volume
        )
        values (%s, %s, %s, %s, %s, %s, %s)
        on conflict (symbol, trade_date)
        do update set
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            volume = excluded.volume
    """

    try:
        cursor = connection.cursor()
        cursor.executemany(query, rows)
        connection.commit()

        print(f"Successfully loaded {len(rows)} raw records.")

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error loading raw data: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def load_dim_symbol(data, connection):
    meta = data["meta"]

    query = """
        insert into analytics.dim_symbol (
            symbol, currency, exchange_timezone,
            exchange, mic_code, type
        )
        values (%s, %s, %s, %s, %s, %s)
        on conflict (symbol)
        do update set
            currency = excluded.currency,
            exchange_timezone = excluded.exchange_timezone,
            exchange = excluded.exchange,
            mic_code = excluded.mic_code,
            type = excluded.type
        returning symbol_id
    """

    try:
        cursor = connection.cursor()

        cursor.execute(query, (
            meta["symbol"],
            meta["currency"],
            meta["exchange_timezone"],
            meta["exchange"],
            meta["mic_code"],
            meta["type"]
        ))

        symbol_id = cursor.fetchone()[0]
        connection.commit()

        print(f"Symbol loaded successfully! symbol_id: {symbol_id}")
        return symbol_id

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error loading symbol: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def load_staging_prices(transformed_df, connection):
    columns = [
        "symbol", "trade_date", "open", "high", "low",
        "close", "volume", "daily_return", "ma_7", "ma_30",
        "ma_90", "rolling_mean_30", "rolling_std_30",
        "zscore_30", "volatility_30d", "cumulative_return",
        "volume_ma_7", "volume_ma_30", "volume_ratio"
    ]

    rows = [
        tuple(
            None if pd.isna(value) else (
                value.date() if column == "trade_date" else value
            )
            for column, value in zip(columns, row)
        )
        for row in transformed_df[columns].itertuples(index=False, name=None)
    ]

    placeholders = ", ".join(["%s"] * len(columns))
    column_names = ", ".join(columns)

    query = f"""
        insert into staging.staging_prices ({column_names})
        values ({placeholders})
        on conflict (symbol, trade_date)
        do update set
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            volume = excluded.volume,
            daily_return = excluded.daily_return,
            ma_7 = excluded.ma_7,
            ma_30 = excluded.ma_30,
            ma_90 = excluded.ma_90,
            rolling_mean_30 = excluded.rolling_mean_30,
            rolling_std_30 = excluded.rolling_std_30,
            zscore_30 = excluded.zscore_30,
            volatility_30d = excluded.volatility_30d,
            cumulative_return = excluded.cumulative_return,
            volume_ma_7 = excluded.volume_ma_7,
            volume_ma_30 = excluded.volume_ma_30,
            volume_ratio = excluded.volume_ratio
    """

    try:
        cursor = connection.cursor()
        cursor.executemany(query, rows)
        connection.commit()

        print(f"Successfully loaded {len(rows)} staging records.")

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error loading staging data: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def load_fact_daily_prices(transformed_df, symbol_id, connection):
    rows = [
        (
            symbol_id,
            row["trade_date"].date(),
            row["open"],
            row["high"],
            row["low"],
            row["close"],
            row["volume"]
        )
        for _, row in transformed_df.iterrows()
    ]

    query = """
        insert into analytics.fact_daily_prices (
            symbol_id, trade_date, open, high, low, close, volume
        )
        values (%s, %s, %s, %s, %s, %s, %s)
        on conflict (symbol_id, trade_date)
        do update set
            open = excluded.open,
            high = excluded.high,
            low = excluded.low,
            close = excluded.close,
            volume = excluded.volume
    """

    try:
        cursor = connection.cursor()
        cursor.executemany(query, rows)
        connection.commit()

        print(f"Successfully loaded {len(rows)} daily price records.")

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error loading daily prices: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def load_fact_metrics(transformed_df, symbol_id, connection):
    metric_columns = [
        "daily_return",
        "ma_7",
        "ma_30",
        "ma_90",
        "rolling_mean_30",
        "rolling_std_30",
        "zscore_30",
        "volatility_30d",
        "cumulative_return",
        "volume_ma_7",
        "volume_ma_30",
        "volume_ratio"
    ]

    rows = []

    for _, row in transformed_df.iterrows():
        values = []

        for column in metric_columns:
            value = row[column]

            if pd.isna(value):
                value = None

            values.append(value)

        rows.append((
            symbol_id,
            row["trade_date"].date(),
            *values
        ))

    query = """
        insert into analytics.fact_metrics (
            symbol_id, trade_date,
            daily_return, ma_7, ma_30, ma_90,
            rolling_mean_30, rolling_std_30, zscore_30,
            volatility_30d, cumulative_return,
            volume_ma_7, volume_ma_30, volume_ratio
        )
        values (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        on conflict (symbol_id, trade_date)
        do update set
            daily_return = excluded.daily_return,
            ma_7 = excluded.ma_7,
            ma_30 = excluded.ma_30,
            ma_90 = excluded.ma_90,
            rolling_mean_30 = excluded.rolling_mean_30,
            rolling_std_30 = excluded.rolling_std_30,
            zscore_30 = excluded.zscore_30,
            volatility_30d = excluded.volatility_30d,
            cumulative_return = excluded.cumulative_return,
            volume_ma_7 = excluded.volume_ma_7,
            volume_ma_30 = excluded.volume_ma_30,
            volume_ratio = excluded.volume_ratio
    """

    try:
        cursor = connection.cursor()
        cursor.executemany(query, rows)
        connection.commit()

        print(f"Successfully loaded {len(rows)} metric records.")

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error loading metrics: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def start_pipeline_run(connection):
    query = """
        insert into analytics.pipeline_runs (status)
        values ('running')
        returning run_id
    """

    try:
        cursor = connection.cursor()
        cursor.execute(query)
        run_id = cursor.fetchone()[0]
        connection.commit()

        print(f"Pipeline run started! run_id: {run_id}")
        return run_id

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error starting pipeline run: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

def finish_pipeline_run(
    run_id, connection, status,
    records_extracted=0, records_loaded=0,
    error_message=None
):
    query = """
        update analytics.pipeline_runs
        set
            end_time = current_timestamp,
            status = %s,
            records_extracted = %s,
            records_loaded = %s,
            error_message = %s
        where run_id = %s
    """

    try:
        cursor = connection.cursor()

        cursor.execute(query, (
            status,
            records_extracted,
            records_loaded,
            error_message,
            run_id
        ))

        connection.commit()
        print(f"Pipeline run {run_id} finished with status: {status}")

    except psycopg2.Error as error:
        connection.rollback()
        print(f"Error finishing pipeline run: {error}")
        raise

    finally:
        if "cursor" in locals():
            cursor.close()

if __name__ == "__main__":
    data = load_raw_json()

    connection = get_db_connection()

    if connection:
        run_id = None
        records_extracted = 0
        records_loaded = 0

        try:
            run_id = start_pipeline_run(connection)

            for stock_data in data:
                symbol = stock_data["meta"]["symbol"]

                print(f"\nProcessing {symbol}...")

                load_raw_prices(stock_data, connection)

                symbol_id = load_dim_symbol(stock_data, connection)

                transformed_df = transform_raw_data(stock_data)

                load_staging_prices(transformed_df, connection)

                load_fact_daily_prices(
                    transformed_df, symbol_id, connection
                )

                load_fact_metrics(
                    transformed_df, symbol_id, connection
                )

                records_extracted += len(stock_data["values"])
                records_loaded += len(transformed_df)

                print(f"{symbol} processed successfully!")

            finish_pipeline_run(
                run_id,
                connection,
                status="success",
                records_extracted=records_extracted,
                records_loaded=records_loaded
            )

        except Exception as error:
            connection.rollback()
            print(f"Pipeline failed: {error}")

            if run_id is not None:
                finish_pipeline_run(
                    run_id,
                    connection,
                    status="failed",
                    records_extracted=records_extracted,
                    records_loaded=records_loaded,
                    error_message=str(error)
                )

        finally:
            connection.close()
            print("Database connection closed.")