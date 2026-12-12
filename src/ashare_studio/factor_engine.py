"""Memory-safe cross-sectional factor computation and triple-evidence testing engine.

Each factor is computed, persisted, and evaluated independently with bounded queries
to guarantee low memory footprint and zero MemoryError even on multi-year panels.
"""

from __future__ import annotations

from typing import Callable

import numpy as np
import pandas as pd

from ashare_bt import FactorTester, align_pit_financial, preprocess_factor
from ashare_studio.repository import StudioRepository

ProgressCB = Callable[[int, str], None]

FACTOR_CATALOG: list[dict] = [
    {
        "name": "rev_5d",
        "label": "5 日短期反转",
        "category": "量价反转",
        "description": "过去 5 个交易日收益率取负，刻画 A 股短线超跌反弹效应（高换手、易受成本侵蚀）。",
    },
    {
        "name": "rev_20d",
        "label": "20 日月度反转",
        "category": "量价反转",
        "description": "过去 20 个交易日收益率取负，A 股经典月频反转因子。",
    },
    {
        "name": "mom_60d",
        "label": "60 日中期动量",
        "category": "趋势动量",
        "description": "过去 60 日累计收益（剔除近 5 日短期反转干扰）。",
    },
    {
        "name": "low_vol_20d",
        "label": "20 日低波动",
        "category": "风险低波",
        "description": "过去 20 日收益率标准差取负，捕捉低波动异象。",
    },
    {
        "name": "low_amp_20d",
        "label": "20 日低振幅",
        "category": "流动性波动",
        "description": "过去 20 日平均日内振幅 (high-low)/pre_close 取负。",
    },
    {
        "name": "roe_pit",
        "label": "PIT 净资产收益率 (ROE)",
        "category": "基本面质量",
        "description": "严格按公告日 ann_date 对齐的最新单季 ROE（零财报前视偏差）。",
    },
    {
        "name": "profit_growth_pit",
        "label": "PIT 净利润增速",
        "category": "基本面成长",
        "description": "严格按公告日 ann_date 对齐的最新净利润增速（零财报前视偏差）。",
    },
]

FACTOR_BY_NAME: dict[str, dict] = {f["name"]: f for f in FACTOR_CATALOG}


def _compute_raw_factors(bars: pd.DataFrame, financials: pd.DataFrame) -> dict[str, pd.DataFrame]:
    df = bars.sort_values(["code", "date"]).copy()
    g = df.groupby("code", sort=False)

    df["ret_1d"] = g["close"].pct_change()
    df["rev_5d"] = -g["close"].pct_change(5)
    df["rev_20d"] = -g["close"].pct_change(20)
    df["mom_60d"] = g["close"].pct_change(60) - g["close"].pct_change(5)
    df["low_vol_20d"] = -g["ret_1d"].rolling(20, min_periods=10).std().reset_index(level=0, drop=True)

    denom = df["pre_close"].where(df["pre_close"] > 0, df["open"])
    df["amp_1d"] = (df["high"] - df["low"]) / denom.replace(0, np.nan)
    df["low_amp_20d"] = -df.groupby("code")["amp_1d"].rolling(20, min_periods=10).mean().reset_index(level=0, drop=True)

    out: dict[str, pd.DataFrame] = {}
    for col in ("rev_5d", "rev_20d", "mom_60d", "low_vol_20d", "low_amp_20d"):
        sub = df[["date", "code", col]].dropna().rename(columns={col: "raw_value"})
        if not sub.empty:
            out[col] = sub

    if not financials.empty:
        pit = align_pit_financial(
            df[["date", "code"]],
            financials,
            value_cols=("roe", "profit_growth"),
            mode="pit",
            ann_date_col="ann_date",
            report_date_col="end_date",
        )
        for src_col, fname in (("roe", "roe_pit"), ("profit_growth", "profit_growth_pit")):
            sub = pit[["date", "code", src_col]].dropna().rename(columns={src_col: "raw_value"})
            if not sub.empty:
                out[fname] = sub

    return out


def compute_and_test_all_factors(
    repo: StudioRepository,
    *,
    horizon: int = 20,
    factor_names: list[str] | None = None,
    progress_cb: ProgressCB | None = None,
) -> list[dict]:
    """Compute selected factors, preprocess cross-sectionally, and store HAC/FM reports."""
    bars = repo.load_bars()
    if bars.empty:
        raise ValueError("本地数据库暂无行情数据，请先在「① 向导与数据」初始化数据集")
    stocks = repo.load_stocks()
    financials = repo.load_financials()

    if progress_cb:
        progress_cb(10, "正在计算原始因子与前向收益...")
    raw_map = _compute_raw_factors(bars, financials)
    target_names = [n for n in (factor_names or list(FACTOR_BY_NAME.keys())) if n in raw_map]

    # Forward return panel for horizon trading days
    b_sorted = bars.sort_values(["code", "date"]).copy()
    b_sorted["fwd_ret"] = b_sorted.groupby("code")["close"].pct_change(horizon).shift(-horizon)
    fwd_df = b_sorted[["date", "code", "fwd_ret"]].dropna()

    size_df = (
        bars[["date", "code", "total_mv"]].dropna()
        if "total_mv" in bars.columns and bars["total_mv"].notna().sum() > 20
        else None
    )
    ind_df = None
    if not stocks.empty and "industry" in stocks.columns and stocks["industry"].nunique() > 1:
        ind_df = bars[["date", "code"]].merge(stocks[["code", "industry"]], on="code", how="left")

    results: list[dict] = []
    total = max(1, len(target_names))
    for idx, fname in enumerate(target_names, start=1):
        if progress_cb:
            pct = 15 + int(80 * idx / total)
            progress_cb(pct, f"正在预处理与检验因子 {fname} ({idx}/{total})...")
        raw = raw_map[fname]
        clean = preprocess_factor(
            raw.rename(columns={"raw_value": "value"}),
            size=size_df,
            industry=ind_df,
        )
        merged = raw.merge(clean, on=["date", "code"], how="inner")
        repo.replace_factor_values(fname, merged)

        tester = FactorTester(clean, fwd_df)
        full_rep = tester.full_report(n_groups=5)
        rank_ic_s = tester.ic_series("spearman").dropna()
        layered = tester.layered_returns(5)

        # Compact chart-ready payload saved alongside metrics (memory-safe & instant UI load)
        ls_dates: list[str] = []
        ls_nav: list[float] = []
        if layered.shape[1] >= 2:
            cols = list(layered.columns)
            ls = (layered[cols[-1]] - layered[cols[0]]).fillna(0.0)
            cum = (1.0 + ls).cumprod()
            ls_dates = [pd.Timestamp(d).strftime("%Y-%m-%d") for d in cum.index]
            ls_nav = [round(float(v), 5) for v in cum.values]

        full_rep["ic_series"] = {
            "dates": [pd.Timestamp(d).strftime("%Y-%m-%d") for d in rank_ic_s.index],
            "values": [round(float(v), 5) for v in rank_ic_s.values],
            "cum_values": [round(float(v), 5) for v in rank_ic_s.cumsum().values],
        }
        full_rep["long_short_series"] = {"dates": ls_dates, "values": ls_nav}
        repo.save_factor_test(fname, horizon, full_rep)
        results.append({"factor_name": fname, "horizon": horizon, "ic": full_rep["ic"]})

    if progress_cb:
        progress_cb(100, f"已完成 {len(results)} 个因子的计算与三重检验！")
    return results


def list_factors_with_stats(repo: StudioRepository) -> list[dict]:
    """Combine catalog metadata with latest persisted factor test statistics."""
    tests = repo.list_factor_tests()
    by_name = {t["factor_name"]: t for t in tests}
    rows = []
    for meta in FACTOR_CATALOG:
        t = by_name.get(meta["name"])
        rows.append(
            {
                **meta,
                "computed": t is not None,
                "horizon": t["horizon"] if t else None,
                "rankic_mean": t["rankic_mean"] if t else None,
                "icir_trad": t["icir_trad"] if t else None,
                "icir_hac": t["icir_hac"] if t else None,
                "tstat_hac": t["tstat_hac"] if t else None,
                "fm_tstat": t["fm_tstat"] if t else None,
                "long_short": t["long_short"] if t else None,
                "n_periods": t["n_periods"] if t else 0,
            }
        )
    return rows


def get_factor_report(repo: StudioRepository, factor_name: str) -> dict | None:
    """Return cached triple-evidence & chart-ready report for a single factor."""
    if factor_name not in FACTOR_BY_NAME:
        return None
    for t in repo.list_factor_tests():
        if t["factor_name"] == factor_name:
            return {**FACTOR_BY_NAME[factor_name], **t}
    return None
