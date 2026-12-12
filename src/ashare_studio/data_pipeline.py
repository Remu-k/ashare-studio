"""Minimal dataset onboarding wizard (Offline Demo / Free AKShare / User Tushare).

Compliance rule: ashare-studio NEVER bundles real market data or API credentials.
The offline demo generates 100% synthetic A-share panels for instant learning;
real market fetching uses the user's own AKShare or Tushare Pro access.
"""

from __future__ import annotations

import os
from datetime import date
from typing import Callable

import numpy as np
import pandas as pd

from ashare_bt import (
    board_of,
    generate_sample_market,
    load_akshare_daily,
    load_tushare_daily,
)
from ashare_studio.repository import StudioRepository

ProgressCB = Callable[[int, str], None]

# Curated 20 liquid CSI 300 blue-chip codes across sectors for quick (<2 min) real-data onboarding
MINIMAL_HS300_CODES: list[str] = [
    "600519.SH", "601318.SH", "600036.SH", "000858.SZ", "300750.SZ",
    "000333.SZ", "600276.SH", "601166.SH", "600900.SH", "002594.SZ",
    "601888.SH", "000001.SZ", "600030.SH", "300059.SZ", "600887.SH",
    "601012.SH", "600309.SH", "002415.SZ", "601899.SH", "688981.SH",
]

SECTOR_NAMES = ["金融", "消费", "医药", "科技", "制造"]


def _emit(cb: ProgressCB | None, pct: int, msg: str) -> None:
    if cb is not None:
        cb(pct, msg)


def _generate_synthetic_financials(bars: pd.DataFrame, seed: int = 42) -> pd.DataFrame:
    """Create quarterly synthetic financials with realistic 25–105 day disclosure lags."""
    rng = np.random.default_rng(seed + 101)
    codes = sorted(bars["code"].unique())
    d_min = pd.Timestamp(bars["date"].min())
    d_max = pd.Timestamp(bars["date"].max())
    quarters = pd.date_range(d_min - pd.Timedelta(days=120), d_max, freq="QE")

    rows: list[dict] = []
    for code in codes:
        base_roe = float(rng.uniform(0.04, 0.24))
        base_pg = float(rng.uniform(-0.15, 0.35))
        base_ep = float(rng.uniform(0.02, 0.12))
        for q_end in quarters:
            # Realistic A-share disclosure lag: FY ~90d, H1 ~50d, Q1/Q3 ~25d
            if q_end.month == 12:
                lag = int(rng.integers(75, 115))
            elif q_end.month == 6:
                lag = int(rng.integers(40, 60))
            else:
                lag = int(rng.integers(18, 32))
            ann = q_end + pd.Timedelta(days=lag)
            rows.append(
                {
                    "code": code,
                    "end_date": q_end,
                    "ann_date": ann,
                    "roe": round(base_roe + float(rng.normal(0, 0.03)), 4),
                    "profit_growth": round(base_pg + float(rng.normal(0, 0.12)), 4),
                    "ep": round(max(0.005, base_ep + float(rng.normal(0, 0.015))), 4),
                }
            )
    return pd.DataFrame(rows)


def init_demo_dataset(
    repo: StudioRepository,
    *,
    n_stocks: int = 50,
    n_days: int = 500,
    seed: int = 42,
    progress_cb: ProgressCB | None = None,
) -> dict:
    """Populate SQLite with a complete synthetic A-share dataset in ~2 seconds."""
    _emit(progress_cb, 10, f"正在生成 {n_stocks} 只合成 A 股 × {n_days} 交易日离线行情...")
    bars, bench = generate_sample_market(n_stocks=n_stocks, n_days=n_days, seed=seed)
    bars["amount"] = bars["close"] * bars["volume"] * 100.0

    # Map IND_0..IND_4 to readable Chinese sector names
    ind_map = {f"IND_{i}": SECTOR_NAMES[i % len(SECTOR_NAMES)] for i in range(10)}
    bars["industry"] = bars["industry"].map(lambda x: ind_map.get(str(x), str(x)))

    _emit(progress_cb, 35, "正在构建股票维度与模拟 PIT 季度财报（含真实披露滞后）...")
    stock_rows = (
        bars.groupby("code", as_index=False)
        .agg(is_st=("is_st", "last"), industry=("industry", "last"))
    )
    stock_rows["name"] = [f"示例股{i+1:02d}" for i in range(len(stock_rows))]
    stock_rows["board"] = stock_rows["code"].map(board_of)
    stock_rows["list_date"] = pd.Timestamp("2018-01-02")
    stock_rows["delist_date"] = pd.NaT

    fin_df = _generate_synthetic_financials(bars, seed=seed)

    _emit(progress_cb, 55, "正在写入本地 SQLite 数据库（WAL 模式）...")
    repo.clear_market_data()
    repo.upsert_stocks(stock_rows)
    n_bars = repo.upsert_bars(bars)
    repo.upsert_benchmark(bench, code="000300.SH")
    n_fin = repo.upsert_financials(fin_df)

    repo.set_meta("dataset_mode", "demo_synthetic")
    repo.set_meta(
        "dataset_label",
        f"离线教学合成集（{n_stocks} 股 × {n_days} 交易日，含主板/创业板/科创板/ST 与 PIT 财报）",
    )
    _emit(progress_cb, 100, "离线教学数据集初始化完成！")
    return {
        "mode": "demo_synthetic",
        "stocks": int(len(stock_rows)),
        "bars": n_bars,
        "financials": n_fin,
    }


def fetch_real_minimal_dataset(
    repo: StudioRepository,
    *,
    source: str = "akshare",
    codes: list[str] | None = None,
    start_date: str = "2021-01-01",
    end_date: str | None = None,
    token: str | None = None,
    progress_cb: ProgressCB | None = None,
) -> dict:
    """Fetch a minimal real A-share dataset via AKShare (free) or user's Tushare token."""
    target_codes = [c.strip().upper() for c in (codes or MINIMAL_HS300_CODES) if c.strip()]
    if not target_codes:
        raise ValueError("股票代码列表不能为空")
    end_d = end_date or date.today().isoformat()
    src = source.strip().lower()
    if src not in {"akshare", "tushare"}:
        raise ValueError(f"不支持的数据源 {source!r}，请选择 'akshare' 或 'tushare'")

    _emit(progress_cb, 15, f"正在通过 {src.upper()} 拉取 {len(target_codes)} 只股票 ({start_date} ~ {end_d})...")
    if src == "akshare":
        bars = load_akshare_daily(target_codes, start_date, end_d, adjust="hfq")
    else:
        tok = (token or os.environ.get("TUSHARE_TOKEN", "")).strip()
        if not tok:
            raise ValueError("未检测到 TUSHARE_TOKEN，请先在向导中配置您本人的 Tushare Token")
        bars = load_tushare_daily(target_codes, start_date, end_d, token=tok)

    if bars.empty:
        raise RuntimeError(f"从 {src} 未拉取到有效日线数据，请检查网络或股票代码格式")

    _emit(progress_cb, 70, f"拉取到 {len(bars):,} 条日线，正在整理基准并写入本地库...")
    bars = bars.sort_values(["code", "date"]).copy()
    bars["pre_close"] = bars.groupby("code")["close"].shift(1)
    if "amount" not in bars.columns:
        bars["amount"] = bars["close"] * bars["volume"]
    bars["is_st"] = False
    bars["total_mv"] = np.nan

    # Equal-weight universe benchmark when external index feed is not requested
    ret_mat = bars.pivot(index="date", columns="code", values="close").pct_change()
    eq_ret = ret_mat.mean(axis=1).fillna(0.0)
    bench = (1.0 + eq_ret).cumprod()

    stock_rows = pd.DataFrame(
        {
            "code": sorted(bars["code"].unique()),
            "name": sorted(bars["code"].unique()),
            "industry": "综合",
            "board": [board_of(c) for c in sorted(bars["code"].unique())],
            "is_st": False,
            "list_date": pd.NaT,
            "delist_date": pd.NaT,
        }
    )

    repo.clear_market_data()
    repo.upsert_stocks(stock_rows)
    n_bars = repo.upsert_bars(bars)
    repo.upsert_benchmark(bench, code="000300.SH")
    repo.set_meta("dataset_mode", f"real_{src}")
    repo.set_meta(
        "dataset_label",
        f"真实行情最小集（{src.upper()} · {len(stock_rows)} 股 · {start_date} ~ {end_d}）",
    )
    _emit(progress_cb, 100, "真实行情最小集采集完成！")
    return {
        "mode": f"real_{src}",
        "stocks": int(len(stock_rows)),
        "bars": n_bars,
        "financials": 0,
    }
