import json
import numpy as np
import pandas as pd

PRICE_COLS = ["open", "high", "low", "close"]
NUMERIC_COLS = PRICE_COLS + ["volume"]
MA_WINDOWS = (7, 30, 90)
ROLL_WINDOW = 30
TRADING_DAYS = 252


# ---------------------------------------------------------------
# 0. JSON from the API -> DataFrame
# ---------------------------------------------------------------
def parse_api_payload(payload):
    if isinstance(payload, str):
        payload = json.loads(payload)
    if payload.get("status") != "ok":
        raise ValueError("API returned status=" + str(payload.get("status")))

    df = pd.DataFrame(payload["values"]).rename(columns={"datetime": "trade_date"})
    df.insert(0, "symbol", payload["meta"]["symbol"])
    return df


# ---------------------------------------------------------------
# 1. Cleaning
# ---------------------------------------------------------------
def clean_prices(df, missing="ffill"):
    if missing not in ("ffill", "drop"):
        raise ValueError("missing must be 'ffill' or 'drop'")

    out = df.copy()

    out.columns = [c.strip().lower() for c in out.columns]
    if "datetime" in out.columns and "trade_date" not in out.columns:
        out = out.rename(columns={"datetime": "trade_date"})

    out["symbol"] = out["symbol"].astype(str).str.strip().str.upper()

    out["trade_date"] = pd.to_datetime(out["trade_date"], utc=True).dt.normalize()

    for col in NUMERIC_COLS:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    for col in PRICE_COLS:
        out.loc[out[col] <= 0, col] = np.nan
    out.loc[out["volume"] < 0, "volume"] = np.nan

    out = out.sort_values(["symbol", "trade_date"])
    out = out.drop_duplicates(subset=["symbol", "trade_date"], keep="last")

    if missing == "ffill":
        out[PRICE_COLS] = out.groupby("symbol")[PRICE_COLS].ffill()
        out = out.dropna(subset=PRICE_COLS + ["volume"])
    else:
        out = out.dropna(subset=NUMERIC_COLS)

    out = out[["symbol", "trade_date"] + NUMERIC_COLS]
    return out.reset_index(drop=True)


# ---------------------------------------------------------------
# 2. Features
# ---------------------------------------------------------------
def add_daily_returns(df):
    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    out["daily_return"] = out.groupby("symbol")["close"].pct_change(fill_method=None)
    return out


def add_moving_averages(df, windows=MA_WINDOWS):
    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    for w in windows:
        out["ma_" + str(w)] = out.groupby("symbol")["close"].transform(
            lambda s: s.rolling(w, min_periods=w).mean()
        )
    return out


def add_rolling_stats(df, window=ROLL_WINDOW):
    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)

    mean = out.groupby("symbol")["close"].transform(
        lambda s: s.rolling(window, min_periods=window).mean()
    )
    std = out.groupby("symbol")["close"].transform(
        lambda s: s.rolling(window, min_periods=window).std()
    )

    out["rolling_mean_" + str(window)] = mean
    out["rolling_std_" + str(window)] = std
    out["zscore_" + str(window)] = (out["close"] - mean) / std.replace(0, np.nan)
    return out


def add_volatility(df, window=ROLL_WINDOW):
    if "daily_return" not in df.columns:
        df = add_daily_returns(df)

    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    rolling_std = out.groupby("symbol")["daily_return"].transform(
        lambda s: s.rolling(window, min_periods=window).std()
    )
    out["volatility_" + str(window) + "d"] = rolling_std * np.sqrt(TRADING_DAYS)
    return out


def add_cumulative_return(df):
    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)
    out["cumulative_return"] = out.groupby("symbol")["close"].transform(
        lambda s: s / s.iloc[0] - 1
    )
    return out


def add_volume_metrics(df, short=7, long=30):
    out = df.sort_values(["symbol", "trade_date"]).reset_index(drop=True)

    out["volume_ma_" + str(short)] = out.groupby("symbol")["volume"].transform(
        lambda s: s.rolling(short, min_periods=short).mean()
    )
    out["volume_ma_" + str(long)] = out.groupby("symbol")["volume"].transform(
        lambda s: s.rolling(long, min_periods=long).mean()
    )
    out["volume_ratio"] = out["volume"] / out["volume_ma_" + str(long)]
    return out


# ---------------------------------------------------------------
# 3. Main function
# ---------------------------------------------------------------
OUTPUT_COLUMNS = (
    ["symbol", "trade_date"]
    + NUMERIC_COLS
    + ["daily_return"]
    + ["ma_" + str(w) for w in MA_WINDOWS]
    + ["rolling_mean_30", "rolling_std_30", "zscore_30"]
    + ["volatility_30d", "cumulative_return"]
    + ["volume_ma_7", "volume_ma_30", "volume_ratio"]
)

def transform(df, missing="ffill"):
    out = clean_prices(df, missing=missing)
    out = add_daily_returns(out)
    out = add_moving_averages(out)
    out = add_rolling_stats(out)
    out = add_volatility(out)
    out = add_cumulative_return(out)
    out = add_volume_metrics(out)
    return out[OUTPUT_COLUMNS]
