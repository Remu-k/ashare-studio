"""Explicit, zero-thesis configuration for ashare-studio.

Default storage is embedded SQLite (WAL mode) inside ``data/ashare_studio.db``.
Optional enterprise backends (SQL Server / PostgreSQL) can be enabled via
``ASHARE_STUDIO_DB_URL`` or ``ASHARE_STUDIO_DB_BACKEND=mssql``.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote_plus

try:
    from dotenv import load_dotenv

    load_dotenv(Path.cwd() / ".env")
except ImportError:
    pass


def default_data_dir() -> Path:
    env_dir = os.environ.get("ASHARE_STUDIO_DATA_DIR", "").strip()
    if env_dir:
        return Path(env_dir).expanduser().resolve()
    return (Path.cwd() / "data").resolve()


def build_mssql_url(
    *,
    server: str = "localhost",
    database: str = "AStockStudio",
    auth: str = "windows",
    user: str = "sa",
    password: str = "",
    driver: str = "ODBC Driver 17 for SQL Server",
) -> str:
    """Build an optional SQLAlchemy mssql+pyodbc URL for SQL Server users."""
    drv = quote_plus(driver)
    if auth.lower() == "windows":
        return (
            f"mssql+pyodbc://{server}/{database}?driver={drv}"
            f"&trusted_connection=yes&TrustServerCertificate=yes"
        )
    return (
        f"mssql+pyodbc://{quote_plus(user)}:{quote_plus(password)}@{server}/{database}"
        f"?driver={drv}&TrustServerCertificate=yes"
    )


def build_sqlite_url(db_path: Path) -> str:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{db_path.as_posix()}"


@dataclass(frozen=True)
class StudioSettings:
    """Runtime settings loaded from environment variables with safe defaults."""

    app_title: str = "ashare-studio · A 股量化研究工作站"
    host: str = "127.0.0.1"
    port: int = 8080
    data_dir: Path = default_data_dir()
    db_url: str = ""
    tushare_token: str = ""
    disclaimer: str = "仅供量化工程与统计方法学习研究，不构成任何证券投资建议，软件不附带真实行情数据。"

    @classmethod
    def from_env(cls, *, data_dir: Path | None = None, db_url: str | None = None) -> "StudioSettings":
        resolved_dir = (data_dir or default_data_dir()).resolve()
        resolved_dir.mkdir(parents=True, exist_ok=True)

        resolved_url = (db_url or os.environ.get("ASHARE_STUDIO_DB_URL", "")).strip()
        if not resolved_url:
            backend = os.environ.get("ASHARE_STUDIO_DB_BACKEND", "sqlite").strip().lower()
            if backend == "mssql":
                resolved_url = build_mssql_url(
                    server=os.environ.get("ASHARE_STUDIO_MSSQL_SERVER", "localhost"),
                    database=os.environ.get("ASHARE_STUDIO_MSSQL_DB", "AStockStudio"),
                    auth=os.environ.get("ASHARE_STUDIO_MSSQL_AUTH", "windows"),
                    user=os.environ.get("ASHARE_STUDIO_MSSQL_USER", "sa"),
                    password=os.environ.get("ASHARE_STUDIO_MSSQL_PASSWORD", ""),
                    driver=os.environ.get(
                        "ASHARE_STUDIO_MSSQL_DRIVER", "ODBC Driver 17 for SQL Server"
                    ),
                )
            else:
                resolved_url = build_sqlite_url(resolved_dir / "ashare_studio.db")

        return cls(
            host=os.environ.get("ASHARE_STUDIO_HOST", "127.0.0.1"),
            port=int(os.environ.get("ASHARE_STUDIO_PORT", "8080")),
            data_dir=resolved_dir,
            db_url=resolved_url,
            tushare_token=os.environ.get("TUSHARE_TOKEN", "").strip(),
        )

    @property
    def backend_name(self) -> str:
        url_l = self.db_url.lower()
        if url_l.startswith("sqlite"):
            return "sqlite"
        if url_l.startswith("mssql"):
            return "mssql"
        if url_l.startswith("postgresql"):
            return "postgresql"
        return url_l.split(":", 1)[0] or "unknown"
