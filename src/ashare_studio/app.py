"""FastAPI application factory for ashare-studio (modern lifespan, zero deprecated hooks)."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from ashare_studio import __version__
from ashare_studio.backtest_service import (
    DISCLAIMER_TEXT,
    preview_portfolio,
    render_report_csv,
    render_report_html,
    run_deflated_sharpe_diagnostic,
    run_honest_backtest,
    run_pit_lookahead_diagnostic,
)
from ashare_studio.config import StudioSettings
from ashare_studio.data_pipeline import (
    MINIMAL_HS300_CODES,
    fetch_real_minimal_dataset,
    init_demo_dataset,
)
from ashare_studio.db import create_studio_engine
from ashare_studio.diagnostics import build_support_bundle, run_selftest
from ashare_studio.factor_engine import (
    compute_and_test_all_factors,
    get_factor_report,
    list_factors_with_stats,
)
from ashare_studio.repository import StudioRepository
from ashare_studio.security import (
    BOOTSTRAP_PATH,
    SafeJSONResponse,
    new_session_token,
    protect_request,
)
from ashare_studio.tasks import StudioTaskManager

FRONTEND_DIR = Path(__file__).resolve().parent / "frontend"


class CachedStaticFiles(StaticFiles):
    async def get_response(self, path: str, scope):  # noqa: ANN001
        resp = await super().get_response(path, scope)
        norm = path.replace("\\", "/")
        if resp.status_code == 200:
            if norm.startswith("vendor/"):
                resp.headers["Cache-Control"] = "public, max-age=604800"
            else:
                resp.headers["Cache-Control"] = "no-cache"
        return resp


# ------------------------------------------------------------------ Request Models
class DemoWizardRequest(BaseModel):
    n_stocks: int = Field(default=50, ge=15, le=120)
    n_days: int = Field(default=500, ge=120, le=1000)
    auto_pipeline: bool = Field(default=True, description="是否自动计算因子并跑通首份 A/B 基准回测")


class FetchWizardRequest(BaseModel):
    source: Literal["akshare", "tushare"] = "akshare"
    codes: list[str] = Field(default_factory=lambda: list(MINIMAL_HS300_CODES[:15]))
    start_date: str = "2021-01-01"
    end_date: str | None = None
    auto_pipeline: bool = True


class TushareTokenRequest(BaseModel):
    token: str = Field(min_length=8, max_length=256)


class ComputeFactorsRequest(BaseModel):
    horizon: int = Field(default=20, ge=1, le=60)
    factor_names: list[str] | None = None


class PortfolioRequest(BaseModel):
    factor_names: list[str] = Field(min_length=1)
    method: Literal["equal", "ic", "max_icir"] = "equal"
    top_n: int = Field(default=12, ge=3, le=100)
    freq: Literal["D", "W", "M", "Q"] = "M"
    weighting: Literal["equal", "score"] = "equal"
    max_weight: float = Field(default=0.12, gt=0.01, le=1.0)
    size_exclude_quantile: float = Field(default=0.20, ge=0.0, le=0.50)
    exclude_st: bool = True
    ic_window: int = Field(default=12, ge=4, le=60)
    horizon: int = Field(default=20, ge=1, le=60)


class BacktestRunRequest(PortfolioRequest):
    name: str = ""
    initial_cash: float = Field(default=1_000_000.0, ge=50_000.0, le=1_000_000_000.0)
    compare_ab: bool = True


class DSRRequest(BaseModel):
    observed_sharpe: float = Field(default=1.8, ge=-5.0, le=10.0)
    n_trials: int = Field(default=100, ge=1, le=10000)
    n_days: int = Field(default=504, ge=60, le=5000)


def _upsert_env_key(env_path: Path, key: str, value: str) -> None:
    lines: list[str] = []
    replaced = False
    if env_path.exists():
        for line in env_path.read_text(encoding="utf-8").splitlines():
            if line.strip().startswith(f"{key}="):
                lines.append(f"{key}={value}")
                replaced = True
            else:
                lines.append(line)
    if not replaced:
        lines.append(f"{key}={value}")
    env_path.parent.mkdir(parents=True, exist_ok=True)
    env_path.write_text("\n".join(lines) + "\n", encoding="utf-8")


def create_app(settings: StudioSettings | None = None) -> FastAPI:
    cfg = settings or StudioSettings.from_env()
    engine = create_studio_engine(cfg.db_url)
    repo = StudioRepository(engine)
    task_mgr = StudioTaskManager()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        yield
        engine.dispose()

    app = FastAPI(
        title=cfg.app_title,
        version=__version__,
        default_response_class=SafeJSONResponse,
        lifespan=lifespan,
    )
    app.state.settings = cfg
    app.state.engine = engine
    app.state.repo = repo
    app.state.tasks = task_mgr
    app.state.session_token = new_session_token()
    app.middleware("http")(protect_request)

    @app.exception_handler(ValueError)
    async def _value_error_handler(_req: Request, exc: ValueError) -> SafeJSONResponse:
        return SafeJSONResponse(status_code=400, content={"detail": str(exc)})

    @app.exception_handler(Exception)
    async def _generic_error_handler(_req: Request, exc: Exception) -> SafeJSONResponse:
        return SafeJSONResponse(status_code=500, content={"detail": f"{type(exc).__name__}: {exc}"})

    # ------------------------------------------------------------------ Session & Health
    @app.get(BOOTSTRAP_PATH)
    def session_bootstrap() -> dict:
        return {"session_token": app.state.session_token}

    @app.get("/api/health")
    def health() -> dict:
        return {
            "status": "ok",
            "app": "ashare-studio",
            "version": __version__,
            "backend": cfg.backend_name,
            "disclaimer": DISCLAIMER_TEXT,
        }

    @app.get("/api/selftest")
    def api_selftest() -> dict:
        return run_selftest(cfg)

    @app.get("/api/support-bundle")
    def api_support_bundle() -> dict:
        return build_support_bundle(cfg, repo)

    # ------------------------------------------------------------------ Page 1: Wizard & Data
    @app.get("/api/dataset/summary")
    def api_dataset_summary() -> dict:
        return {
            **repo.get_dataset_summary(),
            "backend": cfg.backend_name,
            "default_hs300_codes": MINIMAL_HS300_CODES,
            "has_tushare_token": bool(os.environ.get("TUSHARE_TOKEN", "").strip() or cfg.tushare_token),
        }

    @app.post("/api/wizard/demo")
    def api_wizard_demo(req: DemoWizardRequest) -> dict:
        def _job(progress):
            data_info = init_demo_dataset(
                repo, n_stocks=req.n_stocks, n_days=req.n_days, progress_cb=lambda p, m: progress(int(p * 0.35), m)
            )
            first_run_id = None
            if req.auto_pipeline:
                compute_and_test_all_factors(
                    repo, horizon=20, progress_cb=lambda p, m: progress(35 + int(p * 0.45), m)
                )
                progress(85, "正在运行首份「理想 vs 真实」A/B 对比基准回测...")
                bt = run_honest_backtest(
                    repo,
                    name="新手向导首份 A/B 基准回测（反转+低波+PIT ROE）",
                    factor_names=["rev_5d", "low_vol_20d", "roe_pit"],
                    method="equal",
                    top_n=10,
                    freq="W",
                    compare_ab=True,
                )
                first_run_id = bt["run_id"]
            progress(100, "新手向导全流程跑通！可直接前往②-⑤页查看因子与回测图表。")
            return {"dataset": data_info, "first_run_id": first_run_id}

        return task_mgr.submit("一键初始化离线教学集与首份回测", _job)

    @app.post("/api/wizard/fetch")
    def api_wizard_fetch(req: FetchWizardRequest) -> dict:
        def _job(progress):
            data_info = fetch_real_minimal_dataset(
                repo,
                source=req.source,
                codes=req.codes,
                start_date=req.start_date,
                end_date=req.end_date,
                progress_cb=lambda p, m: progress(int(p * 0.6), m),
            )
            first_run_id = None
            if req.auto_pipeline:
                compute_and_test_all_factors(
                    repo, horizon=20, progress_cb=lambda p, m: progress(60 + int(p * 0.30), m)
                )
                progress(92, "正在运行真实行情首份 A/B 回测...")
                bt = run_honest_backtest(
                    repo,
                    name=f"真实行情首份 A/B 回测 ({req.source.upper()})",
                    factor_names=["rev_20d", "low_vol_20d"],
                    method="equal",
                    top_n=min(8, max(3, data_info["stocks"] // 2)),
                    freq="M",
                    compare_ab=True,
                )
                first_run_id = bt["run_id"]
            progress(100, "真实最小数据集采集与首份回测全部完成！")
            return {"dataset": data_info, "first_run_id": first_run_id}

        return task_mgr.submit(f"采集真实最小数据集 ({req.source.upper()})", _job)

    @app.post("/api/config/tushare")
    def api_config_tushare(req: TushareTokenRequest) -> dict:
        tok = req.token.strip()
        os.environ["TUSHARE_TOKEN"] = tok
        env_path = cfg.data_dir.parent / ".env"
        _upsert_env_key(env_path, "TUSHARE_TOKEN", tok)
        return {"saved": True, "message": "TUSHARE_TOKEN 已安全保存至本地 .env（不会回显明文）"}

    @app.get("/api/tasks")
    def api_list_tasks() -> list[dict]:
        return task_mgr.list_recent()

    @app.get("/api/tasks/{task_id}")
    def api_get_task(task_id: str) -> dict:
        task = task_mgr.get(task_id)
        if task is None:
            raise HTTPException(status_code=404, detail="任务不存在")
        return task

    # ------------------------------------------------------------------ Page 2: Factors
    @app.get("/api/factors")
    def api_list_factors() -> list[dict]:
        return list_factors_with_stats(repo)

    @app.post("/api/factors/compute")
    def api_compute_factors(req: ComputeFactorsRequest) -> dict:
        results = compute_and_test_all_factors(
            repo, horizon=req.horizon, factor_names=req.factor_names
        )
        return {"computed_count": len(results), "factors": list_factors_with_stats(repo)}

    @app.get("/api/factors/{factor_name}")
    def api_factor_detail(factor_name: str) -> dict:
        rep = get_factor_report(repo, factor_name)
        if rep is None:
            raise HTTPException(status_code=404, detail=f"因子 {factor_name} 尚未计算或不存在")
        return rep

    # ------------------------------------------------------------------ Page 3: Portfolio
    @app.post("/api/portfolio/preview")
    def api_portfolio_preview(req: PortfolioRequest) -> dict:
        return preview_portfolio(repo, **req.model_dump())

    # ------------------------------------------------------------------ Page 4: Backtests
    @app.get("/api/backtests")
    def api_list_backtests() -> list[dict]:
        return repo.list_backtest_runs()

    @app.post("/api/backtests/run")
    def api_run_backtest(req: BacktestRunRequest) -> dict:
        return run_honest_backtest(repo, **req.model_dump())

    @app.get("/api/backtests/{run_id}")
    def api_get_backtest(run_id: str) -> dict:
        detail = repo.get_backtest_detail(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="回测记录不存在")
        return detail

    @app.get("/api/backtests/{run_id}/export.html")
    def api_export_html(run_id: str) -> HTMLResponse:
        detail = repo.get_backtest_detail(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="回测记录不存在")
        return HTMLResponse(
            content=render_report_html(detail),
            headers={"Content-Disposition": f'attachment; filename="{run_id}_report.html"'},
        )

    @app.get("/api/backtests/{run_id}/export.csv")
    def api_export_csv(run_id: str) -> PlainTextResponse:
        detail = repo.get_backtest_detail(run_id)
        if detail is None:
            raise HTTPException(status_code=404, detail="回测记录不存在")
        return PlainTextResponse(
            content=render_report_csv(detail),
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{run_id}_nav.csv"'},
        )

    # ------------------------------------------------------------------ Page 5: Diagnostics
    @app.post("/api/diagnostics/dsr")
    def api_diag_dsr(req: DSRRequest) -> dict:
        return run_deflated_sharpe_diagnostic(**req.model_dump())

    @app.post("/api/diagnostics/pit")
    def api_diag_pit() -> dict:
        return run_pit_lookahead_diagnostic(repo)

    FRONTEND_DIR.mkdir(parents=True, exist_ok=True)
    app.mount("/", CachedStaticFiles(directory=FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
