create schema if not exists raw;
create schema if not exists staging;
create schema if not exists analytics;

create table if not exists raw.raw_prices (
    raw_id serial primary key,
    symbol varchar(20) not null,
    trade_date date not null,
    open numeric(18, 6),
    high numeric(18, 6),
    low numeric(18, 6),
    close numeric(18, 6),
    volume bigint,
    ingested_at timestamp default current_timestamp,
    unique (symbol, trade_date)
);

create table if not exists staging.staging_prices (
    symbol varchar(20) not null,
    trade_date date not null,
    open numeric(18, 6),
    high numeric(18, 6),
    low numeric(18, 6),
    close numeric(18, 6),
    volume bigint,
    daily_return numeric(18, 8),
    ma_7 numeric(18, 6),
    ma_30 numeric(18, 6),
    ma_90 numeric(18, 6),
    rolling_mean_30 numeric(18, 6),
    rolling_std_30 numeric(18, 6),
    zscore_30 numeric(18, 8),
    volatility_30d numeric(18, 8),
    cumulative_return numeric(18, 8),
    volume_ma_7 numeric(20, 2),
    volume_ma_30 numeric(20, 2),
    volume_ratio numeric(18, 8),
    primary key (symbol, trade_date)
);

create table if not exists analytics.dim_symbol (
    symbol_id serial primary key,
    symbol varchar(20) not null unique,
    currency varchar(10),
    exchange_timezone varchar(50),
    exchange varchar(50),
    mic_code varchar(10),
    type varchar(50)
);

create table if not exists analytics.fact_daily_prices (
    symbol_id integer not null,
    trade_date date not null,
    open numeric(18, 6),
    high numeric(18, 6),
    low numeric(18, 6),
    close numeric(18, 6),
    volume bigint,
    primary key (symbol_id, trade_date),
    foreign key (symbol_id)
        references analytics.dim_symbol(symbol_id)
);

create table if not exists analytics.fact_metrics (
    symbol_id integer not null,
    trade_date date not null,
    daily_return numeric(18, 8),
    ma_7 numeric(18, 6),
    ma_30 numeric(18, 6),
    ma_90 numeric(18, 6),
    rolling_mean_30 numeric(18, 6),
    rolling_std_30 numeric(18, 6),
    zscore_30 numeric(18, 8),
    volatility_30d numeric(18, 8),
    cumulative_return numeric(18, 8),
    volume_ma_7 numeric(20, 2),
    volume_ma_30 numeric(20, 2),
    volume_ratio numeric(18, 8),
    primary key (symbol_id, trade_date),
    foreign key (symbol_id, trade_date)
        references analytics.fact_daily_prices(symbol_id, trade_date)
);

create table if not exists analytics.pipeline_runs (
    run_id serial primary key,
    start_time timestamp not null default current_timestamp,
    end_time timestamp,
    status varchar(20) not null
        check (status in ('running', 'success', 'failed')),
    records_extracted integer default 0
        check (records_extracted >= 0),
    records_loaded integer default 0
        check (records_loaded >= 0),
    error_message text,
    check (end_time is null or end_time >= start_time)
);

create index if not exists idx_raw_prices_trade_date
on raw.raw_prices(trade_date);

create index if not exists idx_staging_prices_trade_date
on staging.staging_prices(trade_date);

create index if not exists idx_fact_daily_prices_trade_date
on analytics.fact_daily_prices(trade_date);

create index if not exists idx_fact_metrics_trade_date
on analytics.fact_metrics(trade_date);