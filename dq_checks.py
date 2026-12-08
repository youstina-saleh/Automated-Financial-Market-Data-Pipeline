import os
import sys
from getpass import getpass

import psycopg2
from dotenv import load_dotenv

load_dotenv()

password = os.getenv("DB_PASSWORD")
report = []


# print a line and keep it for the report file
def log(text):
    print(text)
    report.append(text)


# connect to the database, run one query and return the rows
def run_query(sql):
    conn = psycopg2.connect(
        host=os.getenv("DB_HOST", "localhost"),
        port=os.getenv("DB_PORT", "5432"),
        database=os.getenv("DB_NAME", "Final_Project"),
        user=os.getenv("DB_USER", "postgres"),
        password=password,
    )
    cursor = conn.cursor()
    cursor.execute(sql)
    rows = cursor.fetchall()
    conn.close()
    return rows


# every query returns only the bad rows, so no rows means PASS
def check(name, sql, bad_status="FAIL"):
    rows = run_query(sql)

    if len(rows) == 0:
        log("[PASS] " + name)
        return "PASS"

    log(f"[{bad_status}] {name}: {len(rows)} problem(s)")
    for row in rows:
        log("    - " + " | ".join(str(value) for value in row))
    return bad_status


def run_all_checks():
    results = []

    results.append(check("Last pipeline run", """
        SELECT run_id, status, error_message
        FROM (SELECT * FROM analytics.pipeline_runs ORDER BY run_id DESC LIMIT 1) AS last_run
        WHERE status <> 'success'
    """))

    results.append(check("Row counts", """
        SELECT p.total AS prices, m.total AS metrics
        FROM (SELECT COUNT(*) AS total FROM analytics.fact_daily_prices) AS p,
             (SELECT COUNT(*) AS total FROM analytics.fact_metrics) AS m
        WHERE p.total = 0 OR p.total <> m.total
    """))

    results.append(check("Duplicates in raw", """
        SELECT symbol, trade_date, COUNT(*)
        FROM raw.raw_prices
        GROUP BY symbol, trade_date
        HAVING COUNT(*) > 1
    """))

    results.append(check("Duplicates in fact", """
        SELECT symbol_id, trade_date, COUNT(*)
        FROM analytics.fact_daily_prices
        GROUP BY symbol_id, trade_date
        HAVING COUNT(*) > 1
    """))

    results.append(check("Raw rows missing from fact", """
        SELECT r.symbol, r.trade_date
        FROM raw.raw_prices r
        LEFT JOIN analytics.dim_symbol d ON d.symbol = r.symbol
        LEFT JOIN analytics.fact_daily_prices f
               ON f.symbol_id = d.symbol_id AND f.trade_date = r.trade_date
        WHERE f.trade_date IS NULL
    """, "WARN"))

    # shows the null percentage of each column if there is any null
    results.append(check("Null %", """
        SELECT 'open',   ROUND(100.0 * (COUNT(*) - COUNT(open))   / COUNT(*), 2)
        FROM analytics.fact_daily_prices HAVING COUNT(*) > COUNT(open)
        UNION ALL
        SELECT 'high',   ROUND(100.0 * (COUNT(*) - COUNT(high))   / COUNT(*), 2)
        FROM analytics.fact_daily_prices HAVING COUNT(*) > COUNT(high)
        UNION ALL
        SELECT 'low',    ROUND(100.0 * (COUNT(*) - COUNT(low))    / COUNT(*), 2)
        FROM analytics.fact_daily_prices HAVING COUNT(*) > COUNT(low)
        UNION ALL
        SELECT 'close',  ROUND(100.0 * (COUNT(*) - COUNT(close))  / COUNT(*), 2)
        FROM analytics.fact_daily_prices HAVING COUNT(*) > COUNT(close)
        UNION ALL
        SELECT 'volume', ROUND(100.0 * (COUNT(*) - COUNT(volume)) / COUNT(*), 2)
        FROM analytics.fact_daily_prices HAVING COUNT(*) > COUNT(volume)
    """))

    results.append(check("Price logic", """
        SELECT d.symbol, trade_date
        FROM analytics.fact_daily_prices
        JOIN analytics.dim_symbol d USING (symbol_id)
        WHERE high < low OR high < open OR high < close
           OR low > open OR low > close OR volume <= 0
    """))

    results.append(check("Date gaps", """
        WITH dates AS (
            SELECT symbol_id, trade_date,
                   LAG(trade_date) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS prev_date
            FROM analytics.fact_daily_prices
        )
        SELECT d.symbol, prev_date, trade_date
        FROM dates
        JOIN analytics.dim_symbol d USING (symbol_id)
        WHERE trade_date - prev_date > 4
    """))

    # compare the stored metrics with a new calculation from all the prices
    results.append(check("Metric values", """
        WITH expected AS (
            SELECT symbol_id, trade_date,
                   close / LAG(close) OVER w - 1 AS daily_return,
                   close / FIRST_VALUE(close) OVER w - 1 AS cumulative_return,
                   CASE WHEN COUNT(*) OVER (w ROWS 6 PRECEDING) = 7
                        THEN AVG(close) OVER (w ROWS 6 PRECEDING) END AS ma_7,
                   CASE WHEN COUNT(*) OVER (w ROWS 29 PRECEDING) = 30
                        THEN AVG(close) OVER (w ROWS 29 PRECEDING) END AS ma_30
            FROM analytics.fact_daily_prices
            WINDOW w AS (PARTITION BY symbol_id ORDER BY trade_date)
        )
        SELECT d.symbol, e.trade_date
        FROM expected e
        JOIN analytics.dim_symbol d ON d.symbol_id = e.symbol_id
        JOIN analytics.fact_metrics m
          ON m.symbol_id = e.symbol_id AND m.trade_date = e.trade_date
        WHERE ABS(COALESCE(m.daily_return, 0) - COALESCE(e.daily_return, 0)) > 0.000001
           OR ABS(COALESCE(m.cumulative_return, 0) - COALESCE(e.cumulative_return, 0)) > 0.000001
           OR ABS(COALESCE(m.ma_7, 0) - COALESCE(e.ma_7, 0)) > 0.000001
           OR ABS(COALESCE(m.ma_30, 0) - COALESCE(e.ma_30, 0)) > 0.000001
    """))

    # return above 10%, or z-score above 3 (only for stocks with 20+ days)
    results.append(check("Outliers", """
        WITH returns AS (
            SELECT symbol_id, trade_date, volume,
                   close / LAG(close) OVER (PARTITION BY symbol_id ORDER BY trade_date) - 1 AS r
            FROM analytics.fact_daily_prices
        ),
        stats AS (
            SELECT symbol_id, COUNT(*) AS days,
                   AVG(r) AS avg_r, STDDEV(r) AS std_r,
                   AVG(volume) AS avg_v, STDDEV(volume) AS std_v
            FROM returns
            GROUP BY symbol_id
        )
        SELECT d.symbol, t.trade_date, ROUND(t.r * 100, 2) AS return_pct
        FROM returns t
        JOIN analytics.dim_symbol d ON d.symbol_id = t.symbol_id
        JOIN stats s ON s.symbol_id = t.symbol_id
        WHERE ABS(t.r) > 0.10
           OR (s.days >= 20 AND (ABS(t.r - s.avg_r) > 3 * s.std_r
                              OR ABS(t.volume - s.avg_v) > 3 * s.std_v))
    """, "WARN"))

    results.append(check("Freshness", """
        SELECT d.symbol, MAX(trade_date)
        FROM analytics.fact_daily_prices
        JOIN analytics.dim_symbol d USING (symbol_id)
        GROUP BY d.symbol
        HAVING CURRENT_DATE - MAX(trade_date) > 4
    """))

    return results


if __name__ == "__main__":
    if not password:
        password = getpass("Enter the database password: ")

    results = run_all_checks()

    log(f"PASS = {results.count('PASS')} | WARN = {results.count('WARN')} | FAIL = {results.count('FAIL')}")

    with open("dq_report.txt", "w") as file:
        file.write("\n".join(report))

    if "FAIL" in results:
        sys.exit(1)