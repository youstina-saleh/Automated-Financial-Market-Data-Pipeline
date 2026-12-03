import json
import numpy as np
import pandas as pd

PRICE_COLS = ["open", "high", "low", "close"]
NUMERIC_COLS = PRICE_COLS + ["volume"]
MA_WINDOWS = (7, 30, 90)
ROLL_WINDOW = 30
VOL_SHORT = 7
VOL_LONG = 30
TRADING_DAYS = 252


# ---------------------------------------------------------------
# 0. JSON from the API -> DataFrame
# ---------------------------------------------------------------
def parse_api_payload(payload):
    if isinstance(payload, str):
        payload = json.loads(payload)
    if payload.get("status") != "ok":
        raise ValueError("API returned status=" + str(payload.get("status")))

    values = payload.get("values")
    if not values:
        raise ValueError("API payload has no 'values' rows")
    symbol = payload.get("meta", {}).get("symbol")
    if not symbol:
        raise ValueError("API payload has no meta.symbol")

    df = pd.DataFrame(values).rename(columns={"datetime": "trade_date"})
    df.insert(0, "symbol", symbol)
    return df


# ---------------------------------------------------------------
# 1. Cleaning
# ---------------------------------------------------------------
def clean_prices(df, missing="drop"):
    if missing not in ("ffill", "drop"):
        raise ValueError("missing must be 'ffill' or 'drop'")

    out = df.copy()

    out.columns = [c.strip().lower() for c in out.columns]
    if "datetime" in out.columns and "trade_date" not in out.columns:
        out = out.rename(columns={"datetime": "trade_date"})

    out["symbol"] = out["symbol"].astype(str).str.strip().str.upper()

    out["trade_date"] = pd.to_datetime(out["trade_date"]).dt.normalize()

    for col in NUMERIC_COLS:
        out[col] = pd.to_numeric(out[col], errors="coerce")

    for col in PRICE_COLS:
        out.loc[out[col] <= 0, col] = np.nan
    out.loc[out["volume"] < 0, "volume"] = np.nan

    bad_bar = (
        (out["high"] < out["low"])
        | (out["open"] > out["high"]) | (out["open"] < out["low"])
        | (out["close"] > out["high"]) | (out["close"] < out["low"])
    )
    out.loc[bad_bar, PRICE_COLS] = np.nan

    out = out.sort_values(["symbol", "trade_date"])
    out = out.drop_duplicates(subset=["symbol", "trade_date"], keep="last")

    if missing == "ffill":
        out["is_filled"] = out[PRICE_COLS].isna().any(axis=1)
        out[PRICE_COLS] = out.groupby("symbol")[PRICE_COLS].ffill()
        out = out.dropna(subset=PRICE_COLS + ["volume"])
    else:
        out = out.dropna(subset=NUMERIC_COLS)
        out["is_filled"] = False

    out = out[["symbol", "trade_date"] + NUMERIC_COLS + ["is_filled"]]
    return out.reset_index(drop=True)


# ---------------------------------------------------------------
# 2. Features
# ---------------------------------------------------------------
def _rolling(df, col, window, how):
    return df.groupby("symbol")[col].transform(
        lambda s: getattr(s.rolling(window, min_periods=window), how)()
    )


def add_daily_returns(df):
    out = df.copy()
    out["daily_return"] = out.groupby("symbol")["close"].pct_change(fill_method=None)
    return out


def add_moving_averages(df, windows=MA_WINDOWS):
    out = df.copy()
    for w in windows:
        out[f"ma_{w}"] = _rolling(out, "close", w, "mean")
    return out


def add_rolling_stats(df, window=ROLL_WINDOW):
    out = df.copy()
    mean_col = f"ma_{window}"
    mean = out[mean_col] if mean_col in out.columns else _rolling(out, "close", window, "mean")
    std = _rolling(out, "close", window, "std")

    out[f"rolling_mean_{window}"] = mean
    out[f"rolling_std_{window}"] = std
    out[f"zscore_{window}"] = (out["close"] - mean) / std.replace(0, np.nan)
    return out


def add_volatility(df, window=ROLL_WINDOW):
    out = df if "daily_return" in df.columns else add_daily_returns(df)
    out = out.copy()
    out[f"volatility_{window}d"] = _rolling(out, "daily_return", window, "std") * np.sqrt(TRADING_DAYS)
    return out


def add_cumulative_return(df):
    out = df.copy()
    out["cumulative_return"] = out.groupby("symbol")["close"].transform(
        lambda s: s / s.iloc[0] - 1
    )
    return out


def add_volume_metrics(df, short=VOL_SHORT, long=VOL_LONG):
    out = df.copy()
    out[f"volume_ma_{short}"] = _rolling(out, "volume", short, "mean")
    out[f"volume_ma_{long}"] = _rolling(out, "volume", long, "mean")
    out["volume_ratio"] = out["volume"] / out[f"volume_ma_{long}"].replace(0, np.nan)
    return out


# ---------------------------------------------------------------
# 3. Main function
# ---------------------------------------------------------------
OUTPUT_COLUMNS = (
    ["symbol", "trade_date"]
    + NUMERIC_COLS
    + ["is_filled", "daily_return"]
    + [f"ma_{w}" for w in MA_WINDOWS]
    + [f"rolling_mean_{ROLL_WINDOW}", f"rolling_std_{ROLL_WINDOW}", f"zscore_{ROLL_WINDOW}"]
    + [f"volatility_{ROLL_WINDOW}d", "cumulative_return"]
    + [f"volume_ma_{VOL_SHORT}", f"volume_ma_{VOL_LONG}", "volume_ratio"]
)


def transform(df, missing="drop"):
    out = clean_prices(df, missing=missing)
    out = add_daily_returns(out)
    out = add_moving_averages(out)
    out = add_rolling_stats(out)
    out = add_volatility(out)
    out = add_cumulative_return(out)
    out = add_volume_metrics(out)
    return out[OUTPUT_COLUMNS]
