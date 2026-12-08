-- Q1: Daily return per stock (LAG + CTE)
-- -----------------------------------------------------
WITH prices AS (
    SELECT
        f.symbol_id,
        f.trade_date,
        f.close,
        LAG(f.close) OVER (PARTITION BY f.symbol_id ORDER BY f.trade_date) AS prev_close
    FROM analytics.fact_daily_prices f
)
SELECT
    d.symbol,
    p.trade_date,
    p.close,
    p.prev_close,
    ROUND(((p.close - p.prev_close) / p.prev_close)::NUMERIC, 6)       AS daily_return,
    ROUND(((p.close - p.prev_close) / p.prev_close * 100)::NUMERIC, 2) AS daily_return_pct
FROM prices p
JOIN analytics.dim_symbol d ON d.symbol_id = p.symbol_id
ORDER BY d.symbol, p.trade_date;


-- -----------------------------------------------------
-- Q2: Compare my calculation with daily_return in fact_metrics
-- -----------------------------------------------------
WITH prices AS (
    SELECT
        f.symbol_id,
        f.trade_date,
        f.close,
        LAG(f.close) OVER (PARTITION BY f.symbol_id ORDER BY f.trade_date) AS prev_close
    FROM analytics.fact_daily_prices f
),
my_returns AS (
    SELECT symbol_id, trade_date, (close - prev_close) / prev_close AS my_return
    FROM prices
    WHERE prev_close IS NOT NULL
)
SELECT
    d.symbol,
    COUNT(*)                                  AS days_compared,
    MAX(ABS(r.my_return - m.daily_return))    AS max_difference,
    COUNT(*) FILTER (WHERE m.daily_return IS NULL) AS null_mismatch,
    CASE WHEN MAX(ABS(r.my_return - m.daily_return)) < 0.000001
          AND COUNT(*) FILTER (WHERE m.daily_return IS NULL) = 0
         THEN 'OK' ELSE 'MISMATCH' END        AS status
FROM my_returns r
JOIN analytics.fact_metrics m
     ON m.symbol_id = r.symbol_id AND m.trade_date = r.trade_date
JOIN analytics.dim_symbol d ON d.symbol_id = r.symbol_id
GROUP BY d.symbol
ORDER BY d.symbol;


-- -----------------------------------------------------
-- Q3: Moving averages (7, 30 and 90 days) for AAPL
-- -----------------------------------------------------
SELECT
    d.symbol,
    f.trade_date,
    f.close,
    ROW_NUMBER() OVER (PARTITION BY f.symbol_id ORDER BY f.trade_date) AS day_number,
    CASE WHEN COUNT(*) OVER w7  = 7  THEN ROUND((AVG(f.close) OVER w7)::NUMERIC,  4) END AS ma_7,
    CASE WHEN COUNT(*) OVER w30 = 30 THEN ROUND((AVG(f.close) OVER w30)::NUMERIC, 4) END AS ma_30,
    CASE WHEN COUNT(*) OVER w90 = 90 THEN ROUND((AVG(f.close) OVER w90)::NUMERIC, 4) END AS ma_90
FROM analytics.fact_daily_prices f
JOIN analytics.dim_symbol d ON d.symbol_id = f.symbol_id
WHERE d.symbol = 'AAPL'
WINDOW
    w7  AS (PARTITION BY f.symbol_id ORDER BY f.trade_date ROWS BETWEEN 6  PRECEDING AND CURRENT ROW),
    w30 AS (PARTITION BY f.symbol_id ORDER BY f.trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW),
    w90 AS (PARTITION BY f.symbol_id ORDER BY f.trade_date ROWS BETWEEN 89 PRECEDING AND CURRENT ROW)
ORDER BY f.trade_date;


-- -----------------------------------------------------
-- Q4: Compare my moving averages with ma_7 and ma_30 in fact_metrics
-- -----------------------------------------------------
WITH my_ma AS (
    SELECT
        f.symbol_id,
        f.trade_date,
        CASE WHEN COUNT(*) OVER w7  = 7  THEN AVG(f.close) OVER w7  END AS my_ma_7,
        CASE WHEN COUNT(*) OVER w30 = 30 THEN AVG(f.close) OVER w30 END AS my_ma_30
    FROM analytics.fact_daily_prices f
    WINDOW
        w7  AS (PARTITION BY f.symbol_id ORDER BY f.trade_date ROWS BETWEEN 6  PRECEDING AND CURRENT ROW),
        w30 AS (PARTITION BY f.symbol_id ORDER BY f.trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW)
)
SELECT
    d.symbol,
    COUNT(*) FILTER (WHERE a.my_ma_7  IS NOT NULL)                AS ma7_days_compared,
    MAX(ABS(a.my_ma_7  - m.ma_7))                                 AS ma7_max_diff,
    COUNT(*) FILTER (WHERE a.my_ma_30 IS NOT NULL)                AS ma30_days_compared,
    MAX(ABS(a.my_ma_30 - m.ma_30))                                AS ma30_max_diff,
    COUNT(*) FILTER (WHERE (a.my_ma_7  IS NULL) <> (m.ma_7  IS NULL)
                        OR (a.my_ma_30 IS NULL) <> (m.ma_30 IS NULL)) AS null_mismatch,
    CASE
        WHEN COUNT(*) FILTER (WHERE a.my_ma_7 IS NOT NULL OR a.my_ma_30 IS NOT NULL) = 0
            THEN 'N/A (fewer than 7 days)'
        WHEN COUNT(*) FILTER (WHERE (a.my_ma_7  IS NULL) <> (m.ma_7  IS NULL)
                                 OR (a.my_ma_30 IS NULL) <> (m.ma_30 IS NULL)) > 0
            OR MAX(ABS(a.my_ma_7  - m.ma_7))  >= 0.000001
            OR MAX(ABS(a.my_ma_30 - m.ma_30)) >= 0.000001
            THEN 'MISMATCH'
        ELSE 'OK'
    END AS status
FROM my_ma a
JOIN analytics.fact_metrics m
     ON m.symbol_id = a.symbol_id AND m.trade_date = a.trade_date
JOIN analytics.dim_symbol d ON d.symbol_id = a.symbol_id
GROUP BY d.symbol
ORDER BY d.symbol;


-- -----------------------------------------------------
-- Q5: Best 3 and worst 3 trading days per stock (RANK)
-- -----------------------------------------------------
WITH prices AS (
    SELECT
        symbol_id,
        trade_date,
        close,
        LAG(close) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS prev_close
    FROM analytics.fact_daily_prices
),
returns AS (
    SELECT symbol_id, trade_date, (close - prev_close) / prev_close AS daily_return
    FROM prices
    WHERE prev_close IS NOT NULL
),
ranked AS (
    SELECT
        symbol_id,
        trade_date,
        daily_return,
        RANK() OVER (PARTITION BY symbol_id ORDER BY daily_return DESC) AS best_rank,
        RANK() OVER (PARTITION BY symbol_id ORDER BY daily_return ASC)  AS worst_rank
    FROM returns
)
SELECT
    d.symbol,
    r.trade_date,
    ROUND((r.daily_return * 100)::NUMERIC, 2) AS daily_return_pct,
    r.best_rank,
    r.worst_rank
FROM ranked r
JOIN analytics.dim_symbol d ON d.symbol_id = r.symbol_id
WHERE r.best_rank <= 3 OR r.worst_rank <= 3
ORDER BY d.symbol, r.best_rank;


-- -----------------------------------------------------
-- Q6: Top 3 highest-volume days per stock (ROW_NUMBER + a filter on the CTE)
-- -----------------------------------------------------
WITH ranked_volume AS (
    SELECT
        symbol_id,
        trade_date,
        volume,
        ROW_NUMBER() OVER (PARTITION BY symbol_id ORDER BY volume DESC) AS rn
    FROM analytics.fact_daily_prices
)
SELECT d.symbol, rv.rn AS volume_rank, rv.trade_date, rv.volume
FROM ranked_volume rv
JOIN analytics.dim_symbol d ON d.symbol_id = rv.symbol_id
WHERE rv.rn <= 3
ORDER BY d.symbol, rv.rn;


-- -----------------------------------------------------
-- Q7: Volume statistics per stock (mean and standard deviation)
-- -----------------------------------------------------
SELECT
    d.symbol,
    COUNT(*)                                  AS num_days,
    ROUND(AVG(f.volume))                      AS avg_volume,
    ROUND(STDDEV_SAMP(f.volume))              AS std_volume,
    MIN(f.volume)                             AS min_volume,
    MAX(f.volume)                             AS max_volume
FROM analytics.fact_daily_prices f
JOIN analytics.dim_symbol d ON d.symbol_id = f.symbol_id
GROUP BY d.symbol
ORDER BY avg_volume DESC;


-- -----------------------------------------------------
-- Q8: Volume z-score for each day: the 10 most unusual trading volumes
-- -----------------------------------------------------
WITH volume_stats AS (
    SELECT
        symbol_id,
        trade_date,
        volume,
        AVG(volume)         OVER (PARTITION BY symbol_id) AS avg_volume,
        STDDEV_SAMP(volume) OVER (PARTITION BY symbol_id) AS std_volume
    FROM analytics.fact_daily_prices
)
SELECT
    d.symbol,
    s.trade_date,
    s.volume,
    ROUND(((s.volume - s.avg_volume) / NULLIF(s.std_volume, 0))::NUMERIC, 2) AS volume_zscore
FROM volume_stats s
JOIN analytics.dim_symbol d ON d.symbol_id = s.symbol_id
ORDER BY ABS((s.volume - s.avg_volume) / NULLIF(s.std_volume, 0)) DESC NULLS LAST
LIMIT 10;


-- -----------------------------------------------------
-- Q9: Stock ranking by total return (CTE aggregation + RANK)
-- -----------------------------------------------------
WITH first_dates AS (
    SELECT symbol_id, MIN(trade_date) AS first_date
    FROM analytics.fact_daily_prices
    GROUP BY symbol_id
),
common AS (
    SELECT MAX(first_date) AS common_start
    FROM first_dates
),
period_prices AS (
    SELECT f.symbol_id, f.trade_date, f.close
    FROM analytics.fact_daily_prices f
    CROSS JOIN common c
    WHERE f.trade_date >= c.common_start
),
first_last AS (
    SELECT DISTINCT
        symbol_id,
        FIRST_VALUE(trade_date) OVER w AS start_date,
        LAST_VALUE(trade_date)  OVER w AS end_date,
        FIRST_VALUE(close)      OVER w AS first_close,
        LAST_VALUE(close)       OVER w AS last_close
    FROM period_prices
    WINDOW w AS (
        PARTITION BY symbol_id ORDER BY trade_date
        ROWS BETWEEN UNBOUNDED PRECEDING AND UNBOUNDED FOLLOWING
    )
)
SELECT
    RANK() OVER (ORDER BY (fl.last_close - fl.first_close) / fl.first_close DESC) AS return_rank,
    d.symbol,
    fl.start_date,
    fl.end_date,
    fl.first_close,
    fl.last_close,
    ROUND(((fl.last_close - fl.first_close) / fl.first_close * 100)::NUMERIC, 2) AS total_return_pct
FROM first_last fl
JOIN analytics.dim_symbol d ON d.symbol_id = fl.symbol_id
ORDER BY return_rank;


-- -----------------------------------------------------
-- Q10: Latest day per stock: the price together with the ready-made metrics from fact_metrics
-- -----------------------------------------------------
WITH latest AS (
    SELECT
        symbol_id,
        trade_date,
        ROW_NUMBER() OVER (PARTITION BY symbol_id ORDER BY trade_date DESC) AS rn
    FROM analytics.fact_daily_prices
)
SELECT
    d.symbol,
    f.trade_date,
    f.close,
    ROUND((m.daily_return * 100)::NUMERIC, 2)      AS daily_return_pct,
    ROUND(m.ma_7::NUMERIC, 2)                      AS ma_7,
    ROUND(m.volatility_30d::NUMERIC, 4)            AS volatility_30d,
    ROUND((m.cumulative_return * 100)::NUMERIC, 2) AS cumulative_return_pct,
    ROUND(m.volume_ratio::NUMERIC, 2)              AS volume_ratio
FROM latest l
JOIN analytics.fact_daily_prices f ON f.symbol_id = l.symbol_id AND f.trade_date = l.trade_date
JOIN analytics.fact_metrics      m ON m.symbol_id = l.symbol_id AND m.trade_date = l.trade_date
JOIN analytics.dim_symbol        d ON d.symbol_id = l.symbol_id
WHERE l.rn = 1
ORDER BY d.symbol;

-- -----------------------------------------------------
-- DQ1: Duplicates in raw (the same (symbol, trade_date) appears more than once)
-- -----------------------------------------------------
SELECT
    symbol,
    trade_date,
    COUNT(*) AS times_found
FROM raw.raw_prices
GROUP BY symbol, trade_date
HAVING COUNT(*) > 1
ORDER BY symbol, trade_date;


-- -----------------------------------------------------
-- DQ2: Duplicates in fact_daily_prices
-- -----------------------------------------------------
SELECT symbol_id, trade_date, COUNT(*) AS times_found
FROM analytics.fact_daily_prices
GROUP BY symbol_id, trade_date
HAVING COUNT(*) > 1;


-- -----------------------------------------------------
-- DQ3: Null percentage per column in fact_daily_prices
-- -----------------------------------------------------
SELECT
    COUNT(*) AS total_rows,
    ROUND(100.0 * COUNT(*) FILTER (WHERE symbol_id  IS NULL) / NULLIF(COUNT(*), 0), 2) AS symbol_id_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE trade_date IS NULL) / NULLIF(COUNT(*), 0), 2) AS trade_date_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE open       IS NULL) / NULLIF(COUNT(*), 0), 2) AS open_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE high       IS NULL) / NULLIF(COUNT(*), 0), 2) AS high_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE low        IS NULL) / NULLIF(COUNT(*), 0), 2) AS low_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE close      IS NULL) / NULLIF(COUNT(*), 0), 2) AS close_null_pct,
    ROUND(100.0 * COUNT(*) FILTER (WHERE volume     IS NULL) / NULLIF(COUNT(*), 0), 2) AS volume_null_pct
FROM analytics.fact_daily_prices;


-- -----------------------------------------------------
-- DQ4: Rows in raw that have a missing value
-- -----------------------------------------------------
SELECT *
FROM raw.raw_prices
WHERE open   IS NULL
   OR high   IS NULL
   OR low    IS NULL
   OR close  IS NULL
   OR volume IS NULL;


-- -----------------------------------------------------
-- DQ5: Price logic: high must be the largest, low the smallest, and volume positive
-- -----------------------------------------------------
SELECT d.symbol, f.trade_date, f.open, f.high, f.low, f.close, f.volume
FROM analytics.fact_daily_prices f
JOIN analytics.dim_symbol d ON d.symbol_id = f.symbol_id
WHERE f.high < f.low
   OR f.high < f.open
   OR f.high < f.close
   OR f.low  > f.open
   OR f.low  > f.close
   OR f.volume <= 0;


-- -----------------------------------------------------
-- DQ6: Date gaps: more than 4 days between two consecutive rows
-- -----------------------------------------------------
WITH dates AS (
    SELECT
        symbol_id,
        trade_date,
        LAG(trade_date) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS prev_date
    FROM analytics.fact_daily_prices
)
SELECT d.symbol, dt.prev_date, dt.trade_date, (dt.trade_date - dt.prev_date) AS gap_days
FROM dates dt
JOIN analytics.dim_symbol d ON d.symbol_id = dt.symbol_id
WHERE (dt.trade_date - dt.prev_date) > 4
ORDER BY d.symbol, dt.trade_date;


-- -----------------------------------------------------
-- DQ7: Outliers (1): any day with a return larger than 10%, up or down
-- -----------------------------------------------------
WITH prices AS (
    SELECT
        symbol_id,
        trade_date,
        close,
        LAG(close) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS prev_close
    FROM analytics.fact_daily_prices
)
SELECT
    d.symbol,
    p.trade_date,
    ROUND(((p.close - p.prev_close) / p.prev_close * 100)::NUMERIC, 2) AS daily_return_pct
FROM prices p
JOIN analytics.dim_symbol d ON d.symbol_id = p.symbol_id
WHERE ABS((p.close - p.prev_close) / p.prev_close) > 0.10
ORDER BY d.symbol, p.trade_date;


-- -----------------------------------------------------
-- DQ8: Outliers (2): z-score above 3 (return or volume)
-- -----------------------------------------------------
WITH prices AS (
    SELECT
        symbol_id,
        trade_date,
        volume,
        (close - LAG(close) OVER (PARTITION BY symbol_id ORDER BY trade_date))
            / LAG(close) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS daily_return
    FROM analytics.fact_daily_prices
),
scored AS (
    SELECT
        symbol_id,
        trade_date,
        COUNT(*) OVER (PARTITION BY symbol_id) AS num_days,
        (daily_return - AVG(daily_return) OVER (PARTITION BY symbol_id))
            / NULLIF(STDDEV_SAMP(daily_return) OVER (PARTITION BY symbol_id), 0) AS return_zscore,
        (volume - AVG(volume) OVER (PARTITION BY symbol_id))
            / NULLIF(STDDEV_SAMP(volume) OVER (PARTITION BY symbol_id), 0)       AS volume_zscore
    FROM prices
)
SELECT
    d.symbol,
    s.trade_date,
    ROUND(s.return_zscore::NUMERIC, 2) AS return_zscore,
    ROUND(s.volume_zscore::NUMERIC, 2) AS volume_zscore
FROM scored s
JOIN analytics.dim_symbol d ON d.symbol_id = s.symbol_id
WHERE s.num_days >= 20
  AND (ABS(s.return_zscore) > 3 OR ABS(s.volume_zscore) > 3)
ORDER BY d.symbol, s.trade_date;


-- -----------------------------------------------------
-- DQ9: Freshness: how many days old is the latest date for each stock?
-- -----------------------------------------------------
SELECT
    d.symbol,
    MAX(f.trade_date)                AS last_date,
    CURRENT_DATE - MAX(f.trade_date) AS days_old,
    CASE WHEN CURRENT_DATE - MAX(f.trade_date) > 4 THEN 'STALE' ELSE 'FRESH' END AS status
FROM analytics.fact_daily_prices f
JOIN analytics.dim_symbol d ON d.symbol_id = f.symbol_id
GROUP BY d.symbol
ORDER BY days_old DESC, d.symbol;


-- -----------------------------------------------------
-- DQ10: Stored metrics must match a recalculation from the FULL price history
-- -----------------------------------------------------
WITH history AS (
    SELECT
        symbol_id,
        trade_date,
        close,
        LAG(close)         OVER (PARTITION BY symbol_id ORDER BY trade_date) AS prev_close,
        FIRST_VALUE(close) OVER (PARTITION BY symbol_id ORDER BY trade_date) AS first_close,
        COUNT(*)   OVER w7  AS n7,
        AVG(close) OVER w7  AS avg7,
        COUNT(*)   OVER w30 AS n30,
        AVG(close) OVER w30 AS avg30
    FROM analytics.fact_daily_prices
    WINDOW
        w7  AS (PARTITION BY symbol_id ORDER BY trade_date ROWS BETWEEN 6  PRECEDING AND CURRENT ROW),
        w30 AS (PARTITION BY symbol_id ORDER BY trade_date ROWS BETWEEN 29 PRECEDING AND CURRENT ROW)
),
expected AS (
    SELECT
        symbol_id,
        trade_date,
        (close - prev_close) / prev_close   AS daily_return,
        (close - first_close) / first_close AS cumulative_return,
        CASE WHEN n7  = 7  THEN avg7  END   AS ma_7,
        CASE WHEN n30 = 30 THEN avg30 END   AS ma_30
    FROM history
)
SELECT
    d.symbol,
    e.trade_date,
    m.cumulative_return AS stored_cumulative_return,
    ROUND(e.cumulative_return, 8) AS expected_cumulative_return,
    m.ma_7              AS stored_ma_7,
    ROUND(e.ma_7, 6)    AS expected_ma_7,
    m.ma_30             AS stored_ma_30,
    ROUND(e.ma_30, 6)   AS expected_ma_30
FROM expected e
JOIN analytics.fact_metrics m ON m.symbol_id = e.symbol_id AND m.trade_date = e.trade_date
JOIN analytics.dim_symbol d   ON d.symbol_id = e.symbol_id
WHERE (m.daily_return IS NULL) <> (e.daily_return IS NULL) OR ABS(m.daily_return - e.daily_return) >= 0.000001
   OR (m.cumulative_return IS NULL) <> (e.cumulative_return IS NULL) OR ABS(m.cumulative_return - e.cumulative_return) >= 0.000001
   OR (m.ma_7 IS NULL) <> (e.ma_7 IS NULL) OR ABS(m.ma_7 - e.ma_7) >= 0.000001
   OR (m.ma_30 IS NULL) <> (e.ma_30 IS NULL) OR ABS(m.ma_30 - e.ma_30) >= 0.000001
ORDER BY d.symbol, e.trade_date;


-- -----------------------------------------------------
-- DQ11: Number of days per stock, and check that every price row has exactly one metrics ro
-- -----------------------------------------------------
SELECT
    d.symbol,
    COUNT(f.trade_date)  AS price_rows,
    COUNT(m.trade_date)  AS metrics_rows,
    MIN(f.trade_date)    AS first_date,
    MAX(f.trade_date)    AS last_date
FROM analytics.dim_symbol d
LEFT JOIN analytics.fact_daily_prices f ON f.symbol_id = d.symbol_id
LEFT JOIN analytics.fact_metrics      m ON m.symbol_id = f.symbol_id AND m.trade_date = f.trade_date
GROUP BY d.symbol
ORDER BY d.symbol;


-- -----------------------------------------------------
-- DQ12: Rows in raw that never reached fact_daily_prices
-- -----------------------------------------------------
SELECT r.symbol, r.trade_date
FROM raw.raw_prices r
LEFT JOIN analytics.dim_symbol d        ON d.symbol = r.symbol
LEFT JOIN analytics.fact_daily_prices f ON f.symbol_id = d.symbol_id AND f.trade_date = r.trade_date
WHERE f.trade_date IS NULL
ORDER BY r.symbol, r.trade_date;


-- -----------------------------------------------------
-- DQ13: The latest pipeline run
-- -----------------------------------------------------
SELECT run_id, start_time, end_time, status, records_extracted, records_loaded, error_message
FROM analytics.pipeline_runs
ORDER BY run_id DESC
LIMIT 1;