"""End-to-end automated tests for ashare-studio (DB, factors, A/B backtest, API, security, CLI)."""

from __future__ import annotations

import json
import time
from pathlib import Path

from ashare_studio.cli import main as cli_main
from ashare_studio.config import StudioSettings, build_mssql_url
from ashare_studio.data_pipeline import init_demo_dataset
from ashare_studio.db import create_studio_engine
from ashare_studio.diagnostics import build_support_bundle
from ashare_studio.factor_engine import compute_and_test_all_factors
from ashare_studio.repository import StudioRepository


def test_config_sqlite_default_and_optional_mssql(tmp_path, monkeypatch):
    monkeypatch.delenv("ASHARE_STUDIO_DB_URL", raising=False)
    monkeypatch.delenv("ASHARE_STUDIO_DB_BACKEND", raising=False)
    cfg = StudioSettings.from_env(data_dir=tmp_path / "中文路径_测试")
    assert cfg.backend_name == "sqlite"
    assert cfg.db_url.startswith("sqlite:///")

    mssql_win = build_mssql_url(server="srv1", database="StudioDB", auth="windows")
    assert "mssql+pyodbc://srv1/StudioDB" in mssql_win and "trusted_connection=yes" in mssql_win
    mssql_sql = build_mssql_url(server="srv1", database="StudioDB", auth="sql", user="u1", password="p1")
    assert "u1:p1@srv1/StudioDB" in mssql_sql


def test_sqlite_wal_and_non_ascii_upsert_idempotency(tmp_path):
    cfg = StudioSettings.from_env(data_dir=tmp_path / "量化数据_WAL")
    eng = create_studio_engine(cfg.db_url)
    try:
        repo = StudioRepository(eng)
        info1 = init_demo_dataset(repo, n_stocks=20, n_days=150, seed=7)
        info2 = init_demo_dataset(repo, n_stocks=20, n_days=150, seed=7)
        assert info1["bars"] == info2["bars"] and info1["bars"] > 2000
        s = repo.get_dataset_summary()
        assert s["stock_count"] == 20
        assert s["financial_count"] > 0
        # Bounded single-factor compute & load
        compute_and_test_all_factors(repo, horizon=10, factor_names=["rev_5d", "roe_pit"])
        fv = repo.load_factor_values("rev_5d")
        assert not fv.empty
        assert set(fv.columns) == {"date", "code", "value"}
    finally:
        eng.dispose()


def test_api_security_session_and_origin_guard(studio_client):
    client, headers, _ = studio_client

    # Health & static frontend work cleanly
    r_health = client.get("/api/health")
    assert r_health.status_code == 200
    assert r_health.json()["app"] == "ashare-studio"
    assert client.get("/").status_code == 200

    # Mutating POST without X-Studio-Session must be rejected with 403
    r_no_tok = client.post("/api/diagnostics/dsr", json={"observed_sharpe": 1.5, "n_trials": 50})
    assert r_no_tok.status_code == 403

    # Cross-origin request must be rejected with 403 even with valid token
    r_cross = client.post(
        "/api/diagnostics/dsr",
        json={"observed_sharpe": 1.5, "n_trials": 50},
        headers={**headers, "Origin": "https://evil.example.com"},
    )
    assert r_cross.status_code == 403

    # Valid same-origin + session token succeeds
    r_ok = client.post("/api/diagnostics/dsr", json={"observed_sharpe": 1.8, "n_trials": 100}, headers=headers)
    assert r_ok.status_code == 200
    payload = r_ok.json()
    assert 0.0 <= payload["dsr_prob"] <= 1.0
    assert len(payload["curve"]) >= 8


def test_full_api_workflow_wizard_factors_portfolio_backtest_export(studio_client):
    client, headers, _ = studio_client

    # 1. Start offline demo wizard with full auto pipeline
    r_job = client.post(
        "/api/wizard/demo",
        json={"n_stocks": 25, "n_days": 220, "auto_pipeline": True},
        headers=headers,
    )
    assert r_job.status_code == 200
    task_id = r_job.json()["task_id"]

    # Wait for background task to complete
    final = None
    for _ in range(120):
        final = client.get(f"/api/tasks/{task_id}").json()
        if final["status"] in ("done", "failed"):
            break
        time.sleep(0.1)
    assert final is not None and final["status"] == "done", f"Wizard task failed: {final}"
    first_run_id = final["result"]["first_run_id"]
    assert first_run_id

    # 2. Check factors list & single factor detail (zero MemoryError)
    factors = client.get("/api/factors").json()
    assert len(factors) == 7
    assert all(f["computed"] for f in factors)
    f_detail = client.get("/api/factors/rev_5d").json()
    assert f_detail["name"] == "rev_5d"
    assert len(f_detail["report"]["ic_series"]["dates"]) > 20

    # 3. Preview multi-factor portfolio (IC weighted with horizon+1 shift)
    r_prev = client.post(
        "/api/portfolio/preview",
        json={
            "factor_names": ["rev_5d", "low_vol_20d", "roe_pit"],
            "method": "ic",
            "top_n": 8,
            "freq": "M",
            "max_weight": 0.20,
        },
        headers=headers,
    )
    assert r_prev.status_code == 200
    prev = r_prev.json()
    assert len(prev["holdings"]) > 0
    assert abs(sum(h["weight"] for h in prev["holdings"]) - 1.0) < 1e-3

    # 4. Inspect backtest A/B detail & exports
    bt = client.get(f"/api/backtests/{first_run_id}").json()
    assert "realistic" in bt["series"] and "naive" in bt["series"]
    assert bt["summary"]["phantom_alpha_gap"] is not None

    r_html = client.get(f"/api/backtests/{first_run_id}/export.html")
    assert r_html.status_code == 200
    assert "免责与合规声明" in r_html.text

    r_csv = client.get(f"/api/backtests/{first_run_id}/export.csv")
    assert r_csv.status_code == 200
    assert "realistic_nav,naive_nav,benchmark_nav" in r_csv.text

    # 5. Run PIT look-ahead diagnostic on live SQLite DB
    r_pit = client.post("/api/diagnostics/pit", json={}, headers=headers)
    assert r_pit.status_code == 200
    pit = r_pit.json()
    assert pit["available"] is True
    assert pit["avg_disclosure_lag_days"] > 15


def test_support_bundle_redacts_secrets(tmp_path, monkeypatch):
    secret = "SUPER_SECRET_TUSHARE_TOKEN_99999"
    monkeypatch.setenv("TUSHARE_TOKEN", secret)
    cfg = StudioSettings.from_env(data_dir=tmp_path / "diag_test")
    eng = create_studio_engine(cfg.db_url)
    try:
        bundle = build_support_bundle(cfg, StudioRepository(eng))
        serialized = json.dumps(bundle, ensure_ascii=False)
        assert secret not in serialized
        assert bundle["overall"] == "ok"
    finally:
        eng.dispose()


def test_cli_selftest_and_export_diag(tmp_path, monkeypatch):
    monkeypatch.setenv("ASHARE_STUDIO_DATA_DIR", str(tmp_path / "cli_data"))
    assert cli_main(["selftest"]) == 0
    out_file = tmp_path / "diag.json"
    assert cli_main(["export-diag", "--output", str(out_file)]) == 0
    assert out_file.exists() and json.loads(out_file.read_text(encoding="utf-8"))["app"] == "ashare-studio"


def test_repo_hygiene_no_thesis_or_tsql_or_secrets():
    root = Path(__file__).resolve().parent.parent
    forbidden = ("毕设", "Bishe", "X-Bishe-Session", "朱则坤", "dbo.", "github_pat_", "ghp_")
    hits = []
    for p in root.rglob("*"):
        if not p.is_file():
            continue
        if any(x in p.parts for x in (".git", "__pycache__", ".pytest_cache", "vendor", "data")):
            continue
        if p.name == "test_studio_core.py":
            continue
        txt = p.read_text(encoding="utf-8", errors="ignore")
        for needle in forbidden:
            if needle in txt:
                hits.append((str(p.relative_to(root)), needle))
    assert hits == [], f"Unexpected forbidden strings found: {hits}"
