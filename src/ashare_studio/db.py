"""Dialect-agnostic SQLAlchemy 2.x database layer (SQLite WAL default, SQL Server optional).

Pure standard SQLAlchemy Core schema without vendor-specific T-SQL syntax.
Works seamlessly on SQLite (stdlib, zero install), SQL Server, and PostgreSQL.
"""

from __future__ import annotations

from sqlalchemy import (
    Boolean,
    Column,
    Date,
    DateTime,
    Float,
    Index,
    Integer,
    MetaData,
    String,
    Table,
    Text,
    create_engine,
    event,
)
from sqlalchemy.engine import Engine

metadata = MetaData()

dim_stock = Table(
    "dim_stock",
    metadata,
    Column("code", String(16), primary_key=True),
    Column("name", String(64), nullable=False, default=""),
    Column("industry", String(64), nullable=False, default=""),
    Column("board", String(32), nullable=False, default="main"),
    Column("is_st", Boolean, nullable=False, default=False),
    Column("list_date", Date, nullable=True),
    Column("delist_date", Date, nullable=True),
)

daily_bar = Table(
    "daily_bar",
    metadata,
    Column("date", Date, primary_key=True),
    Column("code", String(16), primary_key=True),
    Column("open", Float, nullable=False),
    Column("high", Float, nullable=False),
    Column("low", Float, nullable=False),
    Column("close", Float, nullable=False),
    Column("pre_close", Float, nullable=True),
    Column("volume", Float, nullable=False, default=0.0),
    Column("amount", Float, nullable=False, default=0.0),
    Column("total_mv", Float, nullable=True),
    Column("is_st", Boolean, nullable=False, default=False),
    Index("ix_daily_bar_code_date", "code", "date"),
)

financial_pit = Table(
    "financial_pit",
    metadata,
    Column("code", String(16), primary_key=True),
    Column("end_date", Date, primary_key=True),
    Column("ann_date", Date, nullable=False),
    Column("roe", Float, nullable=True),
    Column("profit_growth", Float, nullable=True),
    Column("ep", Float, nullable=True),
    Index("ix_financial_pit_ann", "code", "ann_date"),
)

benchmark_bar = Table(
    "benchmark_bar",
    metadata,
    Column("date", Date, primary_key=True),
    Column("code", String(16), primary_key=True),
    Column("close", Float, nullable=False),
)

factor_value = Table(
    "factor_value",
    metadata,
    Column("factor_name", String(32), primary_key=True),
    Column("date", Date, primary_key=True),
    Column("code", String(16), primary_key=True),
    Column("raw_value", Float, nullable=True),
    Column("value", Float, nullable=True),
    Index("ix_factor_value_name_date", "factor_name", "date"),
)

factor_test = Table(
    "factor_test",
    metadata,
    Column("factor_name", String(32), primary_key=True),
    Column("horizon", Integer, primary_key=True),
    Column("rankic_mean", Float, nullable=True),
    Column("ic_mean", Float, nullable=True),
    Column("icir_trad", Float, nullable=True),
    Column("icir_hac", Float, nullable=True),
    Column("tstat_hac", Float, nullable=True),
    Column("fm_tstat", Float, nullable=True),
    Column("long_short", Float, nullable=True),
    Column("n_periods", Integer, nullable=False, default=0),
    Column("report_json", Text, nullable=False, default="{}"),
    Column("updated_at", DateTime, nullable=False),
)

backtest_run = Table(
    "backtest_run",
    metadata,
    Column("run_id", String(48), primary_key=True),
    Column("name", String(128), nullable=False),
    Column("mode", String(32), nullable=False),  # "realistic" | "naive" | "ab"
    Column("params_json", Text, nullable=False, default="{}"),
    Column("summary_json", Text, nullable=False, default="{}"),
    Column("created_at", DateTime, nullable=False),
)

backtest_nav = Table(
    "backtest_nav",
    metadata,
    Column("run_id", String(48), primary_key=True),
    Column("series", String(24), primary_key=True),  # "realistic" | "naive" | "benchmark"
    Column("date", Date, primary_key=True),
    Column("nav", Float, nullable=False),
    Index("ix_backtest_nav_run", "run_id", "series"),
)

dataset_meta = Table(
    "dataset_meta",
    metadata,
    Column("key", String(64), primary_key=True),
    Column("value", Text, nullable=False, default=""),
    Column("updated_at", DateTime, nullable=False),
)


def create_studio_engine(db_url: str) -> Engine:
    """Create SQLAlchemy engine with SQLite WAL/performance pragmas when applicable."""
    is_sqlite = db_url.lower().startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    engine = create_engine(db_url, future=True, pool_pre_ping=True, connect_args=connect_args)

    if is_sqlite:
        @event.listens_for(engine, "connect")
        def _set_sqlite_pragmas(dbapi_conn, _conn_record):  # noqa: ANN001
            cur = dbapi_conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL")
            cur.execute("PRAGMA synchronous=NORMAL")
            cur.execute("PRAGMA foreign_keys=ON")
            cur.execute("PRAGMA temp_store=MEMORY")
            cur.close()

    return engine


def init_schema(engine: Engine) -> None:
    """Idempotently create all ashare-studio tables and indexes."""
    metadata.create_all(engine)
