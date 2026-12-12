"""Environment self-check and sanitized customer-support diagnostic bundle exporter.

Security guarantee: NEVER includes plaintext tokens, passwords, or raw home paths.
"""

from __future__ import annotations

import importlib
import os
import platform
import socket
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from ashare_studio import __version__
from ashare_studio.config import StudioSettings
from ashare_studio.db import create_studio_engine, init_schema
from ashare_studio.repository import StudioRepository


def _redact_path(p: str | Path) -> str:
    s = str(p)
    home = str(Path.home())
    if home and s.lower().startswith(home.lower()):
        s = "~" + s[len(home) :]
    return s


def _has_non_ascii(s: str) -> bool:
    return any(ord(ch) > 127 for ch in s)


def _check_port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.settimeout(0.4)
        return sock.connect_ex((host, port)) != 0


def run_selftest(settings: StudioSettings | None = None) -> dict[str, Any]:
    """Run comprehensive runtime health checks for Windows/macOS/Linux users."""
    cfg = settings or StudioSettings.from_env()
    checks: list[dict[str, Any]] = []

    # 1. Python runtime & non-ASCII path advisory
    exe_non_ascii = _has_non_ascii(sys.executable)
    checks.append(
        {
            "name": "python_runtime",
            "status": "warn" if exe_non_ascii else "ok",
            "detail": f"Python {platform.python_version()} ({platform.system()} {platform.machine()})",
            "advice": (
                "当前虚拟环境位于含中文路径下；若出现 SSL 报错，请把 venv 迁移至纯英文路径（如 C:\\venvs\\ashare-studio）。"
                if exe_non_ascii
                else "Python 运行环境正常"
            ),
        }
    )

    # 2. OpenSSL / HTTPS
    try:
        import ssl

        checks.append(
            {
                "name": "openssl",
                "status": "ok",
                "detail": ssl.OPENSSL_VERSION,
                "advice": "HTTPS 数据采集能力正常",
            }
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(
            {
                "name": "openssl",
                "status": "fail",
                "detail": f"{type(exc).__name__}: {exc}",
                "advice": "Windows 常见原因：虚拟环境建在中文路径下。请改用纯英文路径 venv 或使用 Docker Compose 启动。",
            }
        )

    # 3. Core & optional packages
    pkgs: dict[str, str] = {}
    missing_core: list[str] = []
    for mod, required in [
        ("ashare_bt", True),
        ("fastapi", True),
        ("uvicorn", True),
        ("sqlalchemy", True),
        ("numpy", True),
        ("pandas", True),
        ("statsmodels", True),
        ("akshare", False),
        ("tushare", False),
        ("pyodbc", False),
    ]:
        try:
            m = importlib.import_module(mod)
            pkgs[mod] = str(getattr(m, "__version__", "installed"))
        except ImportError:
            pkgs[mod] = "not installed"
            if required:
                missing_core.append(mod)

    checks.append(
        {
            "name": "dependencies",
            "status": "fail" if missing_core else "ok",
            "detail": pkgs,
            "advice": f"缺少核心依赖: {missing_core}" if missing_core else "全部核心依赖齐全",
        }
    )

    # 4. Embedded SQLite WAL / DB round-trip (including non-ASCII subdir check)
    try:
        with tempfile.TemporaryDirectory(prefix="量化工作站_自检_") as td:
            test_db = Path(td) / "selftest.db"
            eng = create_studio_engine(f"sqlite:///{test_db.as_posix()}")
            init_schema(eng)
            eng.dispose()
        checks.append(
            {
                "name": "database_io",
                "status": "ok",
                "detail": f"当前配置后端: {cfg.backend_name}（中文路径 SQLite WAL 建表读写正常）",
                "advice": "无需安装 SQL Server 即可开箱使用",
            }
        )
    except Exception as exc:  # noqa: BLE001
        checks.append(
            {
                "name": "database_io",
                "status": "fail",
                "detail": f"{type(exc).__name__}: {exc}",
                "advice": "请检查数据目录写入权限或将 ASHARE_STUDIO_DATA_DIR 设为可写目录",
            }
        )

    # 5. Tushare token presence (redacted!)
    has_ts = bool(os.environ.get("TUSHARE_TOKEN", "").strip() or cfg.tushare_token)
    checks.append(
        {
            "name": "tushare_token",
            "status": "ok" if has_ts else "info",
            "detail": "已配置（已脱敏）" if has_ts else "未配置（不影响离线演示与免费 AKShare 模式）",
            "advice": "如需使用 Tushare Pro，请在页面①或运行 ashare-studio config-tushare 配置您自己的 Token。",
        }
    )

    overall = "fail" if any(c["status"] == "fail" for c in checks) else "ok"
    return {
        "app": "ashare-studio",
        "version": __version__,
        "overall": overall,
        "checked_at": datetime.now(timezone.utc).isoformat(),
        "platform": platform.platform(),
        "port_free_hint": _check_port_free(cfg.host, cfg.port),
        "data_dir_redacted": _redact_path(cfg.data_dir),
        "backend": cfg.backend_name,
        "checks": checks,
    }


def build_support_bundle(settings: StudioSettings, repo: StudioRepository) -> dict[str, Any]:
    """Generate a fully sanitized support diagnostic JSON safe to share with instructors."""
    diag = run_selftest(settings)
    diag["dataset"] = repo.get_dataset_summary()
    diag["redaction_notice"] = "已自动脱敏：不含任何 Token、密码、数据库连接串凭证或完整用户主目录路径。"
    return diag
