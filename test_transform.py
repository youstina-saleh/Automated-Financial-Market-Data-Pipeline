import numpy as np
import pandas as pd

import transform as t


def make_prices(n=120, symbol="AAA"):
    rng = np.random.default_rng(0)
    close = 100 * np.cumprod(1 + rng.normal(0, 0.02, n))
    return pd.DataFrame({
        "symbol": symbol,
        "trade_date": pd.bdate_range("2026-01-01", periods=n).astype(str),
        "open": close,
        "high": close * 1.01,
        "low": close * 0.99,
        "close": close,
        "volume": 1_000_000.0,
    })


def test_runs_and_has_expected_columns():
    out = t.transform(make_prices())
    assert list(out.columns) == t.OUTPUT_COLUMNS


def test_daily_and_cumulative_return():
    df = make_prices(3)
    out = t.transform(df)
    c = df["close"]
    assert np.isnan(out["daily_return"].iloc[0])
    assert np.isclose(out["daily_return"].iloc[1], c[1] / c[0] - 1)
    assert np.isclose(out["cumulative_return"].iloc[2], c[2] / c[0] - 1)


def test_moving_average():
    df = make_prices()
    out = t.transform(df)
    assert out["ma_7"].iloc[:6].isna().all()
    assert np.isclose(out["ma_7"].iloc[6], df["close"][:7].mean())


def test_short_history_gives_nan_for_rolling_columns():
    out = t.transform(make_prices(5))
    assert out["ma_7"].isna().all()


def test_bad_row_is_dropped():
    df = make_prices(5)
    df.loc[2, "high"] = 1.0
    assert len(t.transform(df)) == 4


def test_ffill_marks_filled_row():
    df = make_prices(5)
    df.loc[2, "high"] = 1.0
    out = t.transform(df, missing="ffill")
    assert len(out) == 5
    assert out["is_filled"].tolist() == [False, False, True, False, False]


def test_symbols_do_not_mix():
    both = pd.concat([make_prices(10, "AAA"), make_prices(10, "BBB")])
    out = t.transform(both)
    assert out.groupby("symbol")["daily_return"].apply(lambda s: s.iloc[0]).isna().all()
  
