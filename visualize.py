"""
Time-series visualizations for the market data pipeline.

Reads analytics.fact_daily_prices + analytics.fact_metrics from PostgreSQL
and writes interactive Plotly charts (HTML) to the visualizations/ folder:

    <SYMBOL>_timeseries.html   price + moving averages, volume, daily returns
    comparison.html            cumulative return and 30-day volatility, all symbols

Run:  python visualize.py
The database settings come from .env (DB_HOST, DB_PORT, DB_NAME, DB_USER,
DB_PASSWORD). The defaults match the docker-compose.yml database.
"""
import os
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
import psycopg2
from dotenv import load_dotenv
from plotly.subplots import make_subplots

load_dotenv()

OUTPUT_DIR = Path(__file__).resolve().parent / "visualizations"

QUERY = """
    select
        d.symbol, p.trade_date,
        p.close, p.volume,
        m.daily_return, m.ma_7, m.ma_30, m.ma_90,
        m.volatility_30d, m.cumulative_return, m.volume_ma_30
    from analytics.fact_daily_prices p
    join analytics.dim_symbol d on d.symbol_id = p.symbol_id
    join analytics.fact_metrics m
      on m.symbol_id = p.symbol_id and m.trade_date = p.trade_date
    order by d.symbol, p.trade_date
"""

UP, DOWN = "#2e9e5b", "#d64545"
LINE_COLORS = {
    "close": "#1f2a44",
    "ma_7": "#e8a33d",
    "ma_30": "#3b82c4",
    "ma_90": "#9b5fc0",
}
SYMBOL_COLORS = ["#3b82c4", "#e8a33d", "#2e9e5b", "#9b5fc0", "#d64545", "#1f2a44"]


def load_data():
    connection = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5433"),
        database=os.getenv("DB_NAME", "Final_Project"),
        user=os.getenv("DB_USER", "postgres"),
        password=os.getenv("DB_PASSWORD", "postgres"),
    )
    try:
        with connection.cursor() as cursor:
            cursor.execute(QUERY)
            columns = [c[0] for c in cursor.description]
            rows = cursor.fetchall()
    finally:
        connection.close()

    df = pd.DataFrame(rows, columns=columns)
    df["trade_date"] = pd.to_datetime(df["trade_date"])
    for column in df.columns.drop(["symbol", "trade_date"]):
        df[column] = pd.to_numeric(df[column], errors="coerce")
    return df


def symbol_chart(df, symbol):
    fig = make_subplots(
        rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.05,
        row_heights=[0.5, 0.25, 0.25],
        subplot_titles=("Close price and moving averages", "Trading volume", "Daily return"),
    )

    fig.add_trace(go.Scatter(
        x=df["trade_date"], y=df["close"], name="Close",
        line=dict(color=LINE_COLORS["close"], width=2)), row=1, col=1)
    for column, label in (("ma_7", "MA 7"), ("ma_30", "MA 30"), ("ma_90", "MA 90")):
        fig.add_trace(go.Scatter(
            x=df["trade_date"], y=df[column], name=label,
            line=dict(color=LINE_COLORS[column], width=1.5)), row=1, col=1)

    fig.add_trace(go.Bar(
        x=df["trade_date"], y=df["volume"], name="Volume",
        marker_color="#9aa7bd", opacity=0.8), row=2, col=1)
    fig.add_trace(go.Scatter(
        x=df["trade_date"], y=df["volume_ma_30"], name="Volume MA 30",
        line=dict(color="#e8a33d", width=1.5)), row=2, col=1)

    returns = df["daily_return"] * 100
    fig.add_trace(go.Bar(
        x=df["trade_date"], y=returns, name="Daily return %",
        marker_color=[UP if (r or 0) >= 0 else DOWN for r in returns.fillna(0)]),
        row=3, col=1)

    fig.update_yaxes(title_text="Price", row=1, col=1)
    fig.update_yaxes(title_text="Shares", row=2, col=1)
    fig.update_yaxes(title_text="%", row=3, col=1)
    fig.update_layout(
        title=f"{symbol} - price, volume and returns",
        template="plotly_white", height=850, hovermode="x unified",
        legend=dict(orientation="h", y=1.07),
    )
    return fig


def comparison_chart(df):
    fig = make_subplots(
        rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.08,
        subplot_titles=("Cumulative return since first date", "30-day annualized volatility"),
    )

    for i, (symbol, group) in enumerate(df.groupby("symbol")):
        color = SYMBOL_COLORS[i % len(SYMBOL_COLORS)]
        fig.add_trace(go.Scatter(
            x=group["trade_date"], y=group["cumulative_return"] * 100,
            name=symbol, legendgroup=symbol, line=dict(color=color, width=2)),
            row=1, col=1)
        fig.add_trace(go.Scatter(
            x=group["trade_date"], y=group["volatility_30d"] * 100,
            name=symbol, legendgroup=symbol, showlegend=False,
            line=dict(color=color, width=2)), row=2, col=1)

    fig.update_yaxes(title_text="%", row=1, col=1)
    fig.update_yaxes(title_text="%", row=2, col=1)
    fig.update_layout(
        title="Symbol comparison", template="plotly_white", height=750,
        hovermode="x unified", legend=dict(orientation="h", y=1.08),
    )
    return fig


def save(fig, name):
    path = OUTPUT_DIR / name
    fig.write_html(path, include_plotlyjs="cdn")
    print("saved", path.relative_to(OUTPUT_DIR.parent))


def main():
    try:
        df = load_data()
    except psycopg2.OperationalError as error:
        raise SystemExit(
            "Could not connect to the database. Is Docker running "
            "(docker compose up -d)?\n" + str(error)
        )

    if df.empty:
        raise SystemExit(
            "No data in analytics.fact_metrics. Run the market_pipeline DAG first."
        )

    OUTPUT_DIR.mkdir(exist_ok=True)

    for symbol, group in df.groupby("symbol"):
        save(symbol_chart(group, symbol), f"{symbol}_timeseries.html")

    save(comparison_chart(df), "comparison.html")
    print(f"Done: {df['symbol'].nunique()} symbols, {len(df)} rows.")


if __name__ == "__main__":
    main()
