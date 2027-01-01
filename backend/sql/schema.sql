-- Crypto Opportunity Hunter AI — SQLite schema (v1)
-- Designed so every table maps 1:1 to PostgreSQL with minimal type changes:
--   TEXT -> TIMESTAMPTZ for *_at columns, REAL -> DOUBLE PRECISION, INTEGER PRIMARY KEY AUTOINCREMENT -> BIGSERIAL.

CREATE TABLE IF NOT EXISTS scans (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    status         TEXT NOT NULL DEFAULT 'running',   -- running | ok | partial | failed
    exchange       TEXT,
    symbols_scanned INTEGER DEFAULT 0,
    opportunities  INTEGER DEFAULT 0,
    signals_new    INTEGER DEFAULT 0,
    errors         TEXT,                              -- JSON array of strings
    meta           TEXT                              -- JSON object (duration, weights, etc.)
);

CREATE TABLE IF NOT EXISTS signals (
    id                 TEXT PRIMARY KEY,              -- deterministic id (exchange:symbol:direction:hour)
    created_at         TEXT NOT NULL,
    updated_at         TEXT,
    symbol             TEXT NOT NULL,
    exchange           TEXT NOT NULL,
    market_type        TEXT NOT NULL,                 -- spot | swap
    direction          TEXT NOT NULL,                 -- LONG | SHORT
    state              TEXT NOT NULL,                 -- EARLY | CONFIRMED | CONTINUATION | REVERSAL | INVALIDATED
    status             TEXT NOT NULL DEFAULT 'ACTIVE',-- ACTIVE | TP1 | TP2 | TP3 | SL | INVALIDATED | EXPIRED
    opportunity_score  REAL NOT NULL,
    confidence         REAL NOT NULL,
    price              REAL,
    entry_low          REAL,
    entry_high         REAL,
    stop_loss          REAL,
    tp1                REAL,
    tp2                REAL,
    tp3                REAL,
    risk_reward        REAL,
    atr                REAL,
    holding_period     TEXT,
    timeframes_supported TEXT,                        -- JSON array
    data_freshness_sec INTEGER,
    payload            TEXT NOT NULL                  -- full JSON signal document
);
CREATE INDEX IF NOT EXISTS idx_signals_created ON signals(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_signals_symbol ON signals(symbol, exchange);
CREATE INDEX IF NOT EXISTS idx_signals_score ON signals(opportunity_score DESC);
CREATE INDEX IF NOT EXISTS idx_signals_status ON signals(status);

CREATE TABLE IF NOT EXISTS analysis_snapshots (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at    TEXT NOT NULL,
    symbol        TEXT NOT NULL,
    exchange      TEXT NOT NULL,
    market_type   TEXT NOT NULL,
    score         REAL,
    direction     TEXT,
    payload       TEXT NOT NULL                       -- full analysis JSON
);
CREATE INDEX IF NOT EXISTS idx_analysis_symbol ON analysis_snapshots(symbol, exchange, created_at DESC);

CREATE TABLE IF NOT EXISTS markets (
    symbol           TEXT NOT NULL,
    exchange         TEXT NOT NULL,
    market_type      TEXT NOT NULL,
    price            REAL,
    change_24h       REAL,
    quote_volume_24h REAL,
    updated_at       TEXT,
    PRIMARY KEY (symbol, exchange, market_type)
);

CREATE TABLE IF NOT EXISTS notifications (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    dedup_key  TEXT NOT NULL UNIQUE,
    signal_id  TEXT,
    event      TEXT NOT NULL,
    chat_id    TEXT,
    sent_at    TEXT NOT NULL,
    ok         INTEGER NOT NULL DEFAULT 0,
    error      TEXT
);

CREATE TABLE IF NOT EXISTS paper_trades (
    id          TEXT PRIMARY KEY,
    signal_id   TEXT NOT NULL,
    symbol      TEXT NOT NULL,
    exchange    TEXT NOT NULL,
    direction   TEXT NOT NULL,
    entry_low   REAL,
    entry_high  REAL,
    entry_price REAL,
    stop_loss   REAL,
    tp1         REAL,
    tp2         REAL,
    tp3         REAL,
    opened_at   TEXT,
    closed_at   TEXT,
    status      TEXT NOT NULL DEFAULT 'PENDING',      -- PENDING | OPEN | TP1 | TP2 | TP3 | SL | INVALIDATED | EXPIRED
    exit_price  REAL,
    pnl_pct     REAL,
    notes       TEXT,
    remaining_fraction REAL NOT NULL DEFAULT 1.0,
    realized_pnl_pct REAL NOT NULL DEFAULT 0.0,
    tp1_exit_price REAL,
    tp2_exit_price REAL,
    tp3_exit_price REAL,
    fee_bps REAL NOT NULL DEFAULT 5.0,
    slippage_bps REAL NOT NULL DEFAULT 3.0
);
CREATE INDEX IF NOT EXISTS idx_paper_status ON paper_trades(status);

CREATE TABLE IF NOT EXISTS backtests (
    id           TEXT PRIMARY KEY,
    created_at   TEXT NOT NULL,
    symbol       TEXT,
    exchange     TEXT,
    timeframe    TEXT,
    params       TEXT,
    metrics      TEXT,
    equity_curve TEXT
);

CREATE TABLE IF NOT EXISTS news_items (
    id             TEXT PRIMARY KEY,                  -- sha1 of url
    published_at   TEXT,
    source         TEXT,
    title          TEXT NOT NULL,
    url            TEXT NOT NULL,
    symbols        TEXT,                              -- JSON array
    classification TEXT,                              -- confirmed | rumor | unverified
    sentiment      REAL,                              -- -1..1
    summary        TEXT,
    fetched_at     TEXT
);
CREATE INDEX IF NOT EXISTS idx_news_published ON news_items(published_at DESC);

CREATE TABLE IF NOT EXISTS settings_kv (
    key        TEXT PRIMARY KEY,
    value      TEXT,
    updated_at TEXT
);
