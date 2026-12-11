"""SQLite database operations for PulseStream.

Design notes (kept simple on purpose):
* Every function opens its own short-lived connection. This makes it safe to
  use from the generator thread AND from Streamlit's script threads.
* WAL mode lets the dashboard read while the generator writes, so there is
  almost no locking.
* All inserts are done in one transaction per batch with INSERT OR IGNORE, so a
  duplicate event_id is skipped instead of crashing the generator.
"""

import sqlite3
from contextlib import contextmanager
from datetime import datetime

import pandas as pd

import config

EVENT_COLUMNS = [
    "event_id", "timestamp", "ts_epoch", "event_date", "event_type",
    "user_id", "user_name", "gender", "email",
    "product_id", "product_name", "category",
    "device", "city", "state",
    "price", "quantity", "amount", "order_id",
]

# Columns that may be used in GROUP BY (protects against SQL injection)
GROUP_COLUMNS = {"category", "device", "city", "state", "product_name"}
ORDER_COLUMNS = {"gross", "events", "orders", "units", "net", "returned"}

# Reusable aggregate block. "amount" is only non-zero for purchases/returns, and
# we still filter by event_type so views/carts are never counted as sales.
#   gross    = value of completed purchases
#   returned = value of returned purchases
#   net      = gross - returned
_AGG = """
    COUNT(*) AS events,
    COALESCE(SUM(event_type = 'view'), 0) AS views,
    COALESCE(SUM(event_type = 'add_to_cart'), 0) AS carts,
    COALESCE(SUM(event_type = 'purchase'), 0) AS orders,
    COALESCE(SUM(event_type = 'return'), 0) AS returns,
    COALESCE(SUM(CASE WHEN event_type = 'purchase' THEN quantity ELSE 0 END), 0) AS units,
    COALESCE(SUM(CASE WHEN event_type = 'purchase' THEN amount ELSE 0 END), 0) AS gross,
    COALESCE(SUM(CASE WHEN event_type = 'return' THEN amount ELSE 0 END), 0) AS returned,
    COALESCE(SUM(CASE WHEN event_type = 'purchase' THEN amount
                      WHEN event_type = 'return' THEN -amount
                      ELSE 0 END), 0) AS net
"""


# ----------------------------------------------------------------------------
# Connection and schema
# ----------------------------------------------------------------------------
@contextmanager
def get_connection():
    """Open a connection and always close it afterwards."""
    conn = sqlite3.connect(str(config.DB_PATH), timeout=config.DB_TIMEOUT_SECONDS)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA synchronous = NORMAL")
        yield conn
    finally:
        conn.close()


def init_db():
    """Create the database file, tables and indexes if they do not exist."""
    with get_connection() as conn:
        conn.execute("PRAGMA journal_mode = WAL")  # persistent setting for the file
        with conn:  # one transaction
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS events (
                    id           INTEGER PRIMARY KEY AUTOINCREMENT,
                    event_id     TEXT NOT NULL UNIQUE,
                    timestamp    TEXT NOT NULL,      -- 'YYYY-MM-DD HH:MM:SS' (local time)
                    ts_epoch     INTEGER NOT NULL,   -- unix seconds, used for fast time buckets
                    event_date   TEXT NOT NULL,      -- 'YYYY-MM-DD', used for date filters
                    event_type   TEXT NOT NULL
                        CHECK (event_type IN ('view', 'add_to_cart', 'purchase', 'return')),
                    user_id      TEXT NOT NULL,
                    user_name    TEXT NOT NULL,
                    gender       TEXT,
                    email        TEXT,
                    product_id   TEXT NOT NULL,
                    product_name TEXT NOT NULL,
                    category     TEXT NOT NULL,
                    device       TEXT NOT NULL,
                    city         TEXT NOT NULL,
                    state        TEXT NOT NULL,
                    price        REAL NOT NULL,      -- unit price in INR
                    quantity     INTEGER NOT NULL DEFAULT 1,
                    amount       REAL NOT NULL DEFAULT 0,  -- value of purchase/return, else 0
                    order_id     TEXT
                )
                """
            )
            for statement in (
                "CREATE INDEX IF NOT EXISTS idx_events_date ON events(event_date)",
                "CREATE INDEX IF NOT EXISTS idx_events_epoch ON events(ts_epoch)",
                "CREATE INDEX IF NOT EXISTS idx_events_type_id ON events(event_type, id)",
                "CREATE INDEX IF NOT EXISTS idx_events_date_type ON events(event_date, event_type)",
                "CREATE INDEX IF NOT EXISTS idx_events_product ON events(product_id)",
                "CREATE INDEX IF NOT EXISTS idx_events_city ON events(city)",
                "CREATE INDEX IF NOT EXISTS idx_events_category ON events(category)",
            ):
                conn.execute(statement)

            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS admin_user (
                    id            INTEGER PRIMARY KEY CHECK (id = 1),  -- only one admin row
                    username      TEXT NOT NULL,
                    password_hash TEXT NOT NULL,
                    updated_at    TEXT NOT NULL
                )
                """
            )


def check_database():
    """Run a lightweight query. Returns (is_ok, message)."""
    try:
        with get_connection() as conn:
            conn.execute("SELECT 1").fetchone()
        return True, "Database reachable"
    except sqlite3.Error as exc:
        return False, str(exc)


# ----------------------------------------------------------------------------
# Writing events
# ----------------------------------------------------------------------------
def insert_events(events):
    """Insert a list of event dicts in ONE transaction.

    Returns the number of rows really inserted (duplicates are ignored).
    Raises sqlite3.Error if the database cannot be written; the caller decides
    how to handle it.
    """
    if not events:
        return 0
    columns = ", ".join(EVENT_COLUMNS)
    placeholders = ", ".join("?" for _ in EVENT_COLUMNS)
    sql = f"INSERT OR IGNORE INTO events ({columns}) VALUES ({placeholders})"
    rows = [tuple(event[column] for column in EVENT_COLUMNS) for event in events]

    with get_connection() as conn:
        before = conn.total_changes
        with conn:  # commit on success, rollback on error
            conn.executemany(sql, rows)
        return conn.total_changes - before


# ----------------------------------------------------------------------------
# Reading (analytics)
# ----------------------------------------------------------------------------
def _read(sql, params=()):
    with get_connection() as conn:
        return pd.read_sql_query(sql, conn, params=list(params))


def _where(start_date=None, end_date=None, extra=None):
    """Build a WHERE clause from optional date bounds ('YYYY-MM-DD')."""
    clauses, params = [], []
    if start_date:
        clauses.append("event_date >= ?")
        params.append(str(start_date))
    if end_date:
        clauses.append("event_date <= ?")
        params.append(str(end_date))
    if extra:
        clauses.append(extra)
    where = ("WHERE " + " AND ".join(clauses)) if clauses else ""
    return where, params


def get_summary(start_date=None, end_date=None):
    """One-row totals (events, orders, gross, returned, net ...) as a dict."""
    where, params = _where(start_date, end_date)
    df = _read(f"SELECT {_AGG} FROM events {where}", params)
    return df.iloc[0].to_dict()


def get_group_stats(group_col, start_date=None, end_date=None, order_by="gross", limit=None):
    """Totals grouped by category / device / city / state / product_name."""
    if group_col not in GROUP_COLUMNS:
        raise ValueError(f"Cannot group by {group_col!r}")
    if order_by not in ORDER_COLUMNS:
        raise ValueError(f"Cannot order by {order_by!r}")
    where, params = _where(start_date, end_date)
    sql = (
        f"SELECT {group_col} AS name, {_AGG} FROM events {where} "
        f"GROUP BY {group_col} ORDER BY {order_by} DESC LIMIT ?"
    )
    return _read(sql, params + [limit if limit else -1])


def get_time_series(since_epoch, bucket_seconds, until_epoch=None):
    """Totals per time bucket (used for the live 60s / 1h / 5h charts)."""
    sql = (
        f"SELECT (ts_epoch / ?) * ? AS bucket, {_AGG} FROM events "
        "WHERE ts_epoch >= ? "
    )
    params = [int(bucket_seconds), int(bucket_seconds), int(since_epoch)]
    if until_epoch is not None:
        sql += "AND ts_epoch <= ? "
        params.append(int(until_epoch))
    sql += "GROUP BY bucket ORDER BY bucket"
    return _read(sql, params)


def get_daily_stats(start_date=None, end_date=None):
    """Totals per calendar day."""
    where, params = _where(start_date, end_date)
    sql = f"SELECT event_date, {_AGG} FROM events {where} GROUP BY event_date ORDER BY event_date"
    return _read(sql, params)


def get_daily_group(group_col, start_date=None, end_date=None):
    """Totals per day AND per category/product/city (for trend charts)."""
    if group_col not in GROUP_COLUMNS:
        raise ValueError(f"Cannot group by {group_col!r}")
    where, params = _where(start_date, end_date)
    sql = (
        f"SELECT event_date, {group_col} AS name, {_AGG} FROM events {where} "
        f"GROUP BY event_date, {group_col} ORDER BY event_date"
    )
    return _read(sql, params)


def get_recent_events(limit=20):
    sql = (
        "SELECT timestamp, event_type, product_name, user_name, city, state, "
        "gender, email, price, quantity, amount FROM events ORDER BY id DESC LIMIT ?"
    )
    return _read(sql, [int(limit)])


def get_recent_purchases(limit=10):
    sql = (
        "SELECT timestamp, product_name, user_name, city, quantity, amount "
        "FROM events WHERE event_type = 'purchase' ORDER BY id DESC LIMIT ?"
    )
    return _read(sql, [int(limit)])


def get_events_for_export(start_date=None, end_date=None, limit=50000):
    where, params = _where(start_date, end_date)
    sql = f"SELECT {', '.join(EVENT_COLUMNS)} FROM events {where} ORDER BY id LIMIT ?"
    return _read(sql, params + [int(limit)])


def get_date_range():
    """(first_date, last_date) of stored events, or (None, None) if empty."""
    with get_connection() as conn:
        row = conn.execute("SELECT MIN(event_date), MAX(event_date) FROM events").fetchone()
    return row[0], row[1]


def count_events():
    with get_connection() as conn:
        return conn.execute("SELECT COUNT(*) FROM events").fetchone()[0]


def get_last_event_time():
    """Timestamp string of the newest stored event, or None."""
    with get_connection() as conn:
        row = conn.execute("SELECT timestamp FROM events ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else None


# ----------------------------------------------------------------------------
# Admin account storage
# ----------------------------------------------------------------------------
def get_admin():
    """Return {'username', 'password_hash'} or None if no admin exists yet."""
    with get_connection() as conn:
        row = conn.execute("SELECT username, password_hash FROM admin_user WHERE id = 1").fetchone()
    return dict(row) if row else None


def save_admin(username, password_hash):
    """Create or replace the single admin row."""
    now = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    with get_connection() as conn:
        with conn:
            conn.execute(
                "INSERT OR REPLACE INTO admin_user (id, username, password_hash, updated_at) "
                "VALUES (1, ?, ?, ?)",
                (username, password_hash, now),
            )
