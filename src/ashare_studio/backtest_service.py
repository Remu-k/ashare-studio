"""Portfolio combination, honest vs naive A/B backtesting, diagnostics, and report export.

All trading constraints and statistical tests delegate directly to ``ashare_bt`` so
open-source Lite and Course Edition share a single, battle-tested quantitative kernel.
"""

from __future__ import annotations

import csv
import html
import io
import uuid
from datetime import datetime, timezone

import numpy as np
import pandas as pd

from ashare_bt import (
    BacktestConfig,
    BacktestEngine,
    align_pit_financial,
    build_top_n_weights,
    combine_factors,
    deflated_sharpe,
    equal_weight,
    ic_weight,
    max_icir_weight,
    sharpe_ratio,
)
from ashare_studio.repository import StudioRepository

DISCLAIMER_TEXT = "仅供量化工程与统计方法学习研究，不构成任何证券投资建议，软件不附带真实行情数据。"


def _build_composite_and_weights(
    repo: StudioRepository,
    *,
    factor_names: list[str],
    method: str = "equal",
    top_n: int = 12,
    freq: str = "M",
    weighting: str = "equal",
    max_weight: float = 0.12,
    size_exclude_quantile: float = 0.20,
    exclude_st: bool = True,
    ic_window: int = 12,
    horizon: int = 20,
) -> tuple[pd.DataFrame, pd.DataFrame, dict[str, float], pd.DataFrame]:
    if not factor_names:
        raise ValueError("请至少选择 1 个因子")
    if method not in {"equal", "ic", "max_icir"}:
        raise ValueError(f"不支持的合成方法: {method!r}")

    bars = repo.load_bars()
    if bars.empty:
        raise ValueError("数据库暂无行情数据，请先初始化数据集")

    frames = []
    for fname in factor_names:
        fv = repo.load_factor_values(fname)
        if fv.empty:
            raise ValueError(f"因子 {fname} 尚未计算，请先在「② 因子研究」点击计算因子")
        frames.append(fv.set_index(["date", "code"])["value"].rename(fname))

    scores_wide = pd.concat(frames, axis=1).sort_index()
    if scores_wide.empty:
        raise ValueError("所选因子没有重叠有效观测")

    if method == "equal":
        w_obj = equal_weight(scores_wide)
        latest_weights = {str(k): round(float(v), 4) for k, v in w_obj.items()}
    else:
        b_sorted = bars.sort_values(["code", "date"]).copy()
        b_sorted["fwd_ret"] = b_sorted.groupby("code")["close"].pct_change(horizon).shift(-horizon)
        fwd_df = b_sorted[["date", "code", "fwd_ret"]].dropna()
        if method == "ic":
            w_obj = ic_weight(scores_wide, fwd_df, window=ic_window, horizon=horizon)
        else:
            w_obj = max_icir_weight(scores_wide, fwd_df, window=ic_window, horizon=horizon)
        valid_rows = w_obj.dropna(how="all")
        if valid_rows.empty:
            latest_weights = {c: round(1.0 / len(factor_names), 4) for c in factor_names}
        else:
            last = valid_rows.iloc[-1].fillna(0.0)
            latest_weights = {str(k): round(float(v), 4) for k, v in last.items()}

    composite = combine_factors(scores_wide, w_obj)
    mc = (
        bars[["date", "code", "total_mv"]]
        if size_exclude_quantile > 0 and bars["total_mv"].notna().sum() > 20
        else None
    )
    st_df = bars[["date", "code", "is_st"]] if exclude_st else None

    target_weights = build_top_n_weights(
        composite,
        top_n=top_n,
        freq=freq,
        weighting=weighting,
        max_weight=max_weight,
        market_cap=mc,
        size_exclude_quantile=size_exclude_quantile,
        exclude_st=st_df,
    )
    return bars, target_weights, latest_weights, composite


def preview_portfolio(repo: StudioRepository, **kwargs) -> dict:
    """Preview latest rebalance holdings and factor weights without executing backtest."""
    _, tw, latest_weights, _ = _build_composite_and_weights(repo, **kwargs)
    if tw.empty:
        raise ValueError("当前过滤条件下未能生成任何目标持仓")
    stocks = repo.load_stocks()
    name_map = dict(zip(stocks["code"], stocks["name"])) if not stocks.empty else {}
    ind_map = dict(zip(stocks["code"], stocks["industry"])) if not stocks.empty else {}

    last_date = tw["date"].max()
    latest = tw[tw["date"] == last_date].sort_values("weight", ascending=False)
    holdings = [
        {
            "code": str(r.code),
            "name": str(name_map.get(r.code, r.code)),
            "industry": str(ind_map.get(r.code, "")),
            "weight": round(float(r.weight), 4),
        }
        for r in latest.itertuples(index=False)
    ]
    return {
        "rebalance_count": int(tw["date"].nunique()),
        "latest_date": pd.Timestamp(last_date).strftime("%Y-%m-%d"),
        "factor_weights": latest_weights,
        "holdings": holdings,
    }


def run_honest_backtest(
    repo: StudioRepository,
    *,
    name: str = "",
    factor_names: list[str],
    method: str = "equal",
    top_n: int = 12,
    freq: str = "M",
    weighting: str = "equal",
    max_weight: float = 0.12,
    size_exclude_quantile: float = 0.20,
    exclude_st: bool = True,
    initial_cash: float = 1_000_000.0,
    compare_ab: bool = True,
    ic_window: int = 12,
    horizon: int = 20,
) -> dict:
    """Execute realistic A-share backtest (plus optional naive A/B benchmark) and persist."""
    bars, tw, latest_weights, _ = _build_composite_and_weights(
        repo,
        factor_names=factor_names,
        method=method,
        top_n=top_n,
        freq=freq,
        weighting=weighting,
        max_weight=max_weight,
        size_exclude_quantile=size_exclude_quantile,
        exclude_st=exclude_st,
        ic_window=ic_window,
        horizon=horizon,
    )
    bench = repo.load_benchmark("000300.SH")
    bench_arg = bench if not bench.empty else None

    res_real = BacktestEngine(tw, bars, BacktestConfig.realistic(initial_cash=initial_cash)).run()
    s_real = res_real.summary(benchmark_nav=bench_arg)

    nav_map: dict[str, pd.Series] = {"realistic": res_real.nav}
    if bench_arg is not None:
        aligned_b = bench_arg.reindex(res_real.nav.index).ffill().bfill()
        nav_map["benchmark"] = aligned_b

    s_naive = None
    phantom_gap = None
    if compare_ab:
        res_naive = BacktestEngine(tw, bars, BacktestConfig.naive(initial_cash=initial_cash)).run()
        s_naive = res_naive.summary(benchmark_nav=bench_arg)
        nav_map["naive"] = res_naive.nav
        phantom_gap = float(s_naive["annual_return"] - s_real["annual_return"])

    run_id = f"bt_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:6]}"
    run_name = name.strip() or f"{'+'.join(factor_names[:3])} ({method}/{freq}/Top-{top_n})"
    params = {
        "factor_names": factor_names,
        "method": method,
        "factor_weights": latest_weights,
        "top_n": top_n,
        "freq": freq,
        "weighting": weighting,
        "max_weight": max_weight,
        "size_exclude_quantile": size_exclude_quantile,
        "exclude_st": exclude_st,
        "initial_cash": initial_cash,
        "compare_ab": compare_ab,
    }

    recent_trades = []
    if not res_real.trades.empty:
        tail = res_real.trades.tail(120).iloc[::-1]
        for r in tail.itertuples(index=False):
            recent_trades.append(
                {
                    "date": pd.Timestamp(r.date).strftime("%Y-%m-%d"),
                    "signal_date": pd.Timestamp(r.signal_date).strftime("%Y-%m-%d"),
                    "code": str(r.code),
                    "side": str(r.side),
                    "shares": int(r.shares),
                    "price": round(float(r.price), 3),
                    "cost": round(float(r.cost), 2),
                }
            )

    summary_payload = {
        "realistic": s_real,
        "naive": s_naive,
        "phantom_alpha_gap": phantom_gap,
        "recent_trades": recent_trades,
    }
    repo.save_backtest_run(
        run_id=run_id,
        name=run_name,
        mode="ab" if compare_ab else "realistic",
        params=params,
        summary=summary_payload,
        nav_series=nav_map,
    )
    detail = repo.get_backtest_detail(run_id)
    assert detail is not None
    return detail


def run_deflated_sharpe_diagnostic(
    *,
    observed_sharpe: float,
    n_trials: int,
    n_days: int = 504,
) -> dict:
    """Compute Deflated Sharpe Ratio probability + trial sweep curve for Page 5."""
    rng = np.random.default_rng(2026)
    dummy_ret = pd.Series(rng.normal(0.0, 0.012, size=max(60, int(n_days))))
    prob = deflated_sharpe(float(observed_sharpe), n_trials=max(1, int(n_trials)), returns=dummy_ret)

    # Sweep trial counts for visual comparison curve
    sweep_trials = sorted(set([1, 5, 10, 25, 50, 100, 250, 500, max(1, int(n_trials))]))
    curve = [
        {
            "n_trials": k,
            "dsr_prob": round(float(deflated_sharpe(float(observed_sharpe), n_trials=k, returns=dummy_ret)), 4),
        }
        for k in sweep_trials
    ]
    verdict = "通过 95% 显著性门槛（具备统计稳健性）" if prob >= 0.95 else "未通过 95% 显著性门槛（警惕过拟合 / 多重试错水分）"
    return {
        "observed_sharpe": round(float(observed_sharpe), 4),
        "n_trials": int(n_trials),
        "n_days": int(n_days),
        "dsr_prob": round(float(prob), 4),
        "verdict": verdict,
        "curve": curve,
    }


def run_pit_lookahead_diagnostic(repo: StudioRepository) -> dict:
    """Quantify financial PIT vs report-date look-ahead bias on the active SQLite dataset."""
    bars = repo.load_bars()
    fin = repo.load_financials()
    if bars.empty or fin.empty:
        return {
            "available": False,
            "message": "当前数据集不包含季度财报（请先加载离线教学数据集或导入含 ann_date 的财报表）。",
        }

    bench = repo.load_benchmark("000300.SH")
    bench_arg = bench if not bench.empty else None

    def _run_mode(mode: str):
        aligned = align_pit_financial(
            bars[["date", "code"]],
            fin,
            value_cols=("roe", "profit_growth"),
            mode=mode,
            ann_date_col="ann_date",
            report_date_col="end_date",
        ).dropna(subset=["roe", "profit_growth"])
        aligned["score"] = (
            0.5 * aligned.groupby("date")["roe"].rank(pct=True)
            + 0.5 * aligned.groupby("date")["profit_growth"].rank(pct=True)
        )
        tw = build_top_n_weights(aligned[["date", "code", "score"]], top_n=10, freq="M", max_weight=0.15)
        res = BacktestEngine(tw, bars, BacktestConfig.realistic()).run()
        return res.summary(benchmark_nav=bench_arg)

    s_pit = _run_mode("pit")
    s_rep = _run_mode("report_date")
    avg_lag = float((pd.to_datetime(fin["ann_date"]) - pd.to_datetime(fin["end_date"])).dt.days.mean())
    return {
        "available": True,
        "avg_disclosure_lag_days": round(avg_lag, 1),
        "pit_annual_return": round(float(s_pit["annual_return"]), 4),
        "pit_sharpe": round(float(s_pit["sharpe_ratio"]), 4),
        "report_date_annual_return": round(float(s_rep["annual_return"]), 4),
        "report_date_sharpe": round(float(s_rep["sharpe_ratio"]), 4),
        "lookahead_gap_annual": round(float(s_rep["annual_return"] - s_pit["annual_return"]), 4),
    }


def render_report_html(detail: dict) -> str:
    """Render a standalone, print-ready HTML backtest report (zero external CDN)."""
    real = detail["summary"].get("realistic") or {}
    naive = detail["summary"].get("naive")
    gap = detail["summary"].get("phantom_alpha_gap")
    params = detail.get("params") or {}
    rejs = real.get("rejection_breakdown") or {}

    def pct(v):
        return f"{v * 100:+.2f}%" if isinstance(v, (int, float)) else "-"

    def num(v):
        return f"{v:.2f}" if isinstance(v, (int, float)) else "-"

    naive_row = ""
    if naive:
        naive_row = f"""
        <tr>
          <td>理想回测（同日收盘/无约束/零成本）</td>
          <td>{pct(naive.get('annual_return'))}</td>
          <td>{num(naive.get('sharpe_ratio'))}</td>
          <td>{pct(naive.get('max_drawdown'))}</td>
          <td>{naive.get('rejection_count', 0)}</td>
          <td>¥{naive.get('total_cost', 0):,.0f}</td>
        </tr>"""

    gap_banner = (
        f"<p class='gap'>A/B 规则与成本水分差：<strong>{pct(gap)} / 年</strong>（理想回测年化 − 真实规则年化）</p>"
        if gap is not None
        else ""
    )
    rej_items = " · ".join(f"{html.escape(str(k))}: {v}" for k, v in rejs.items()) or "无拒单"
    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>回测报告 - {html.escape(str(detail.get('name', '')))}</title>
<style>
  body {{ font-family: "Microsoft YaHei", "PingFang SC", sans-serif; color: #1e293b; max-width: 920px; margin: 32px auto; padding: 0 20px; line-height: 1.65; }}
  h1 {{ font-size: 22px; margin-bottom: 4px; color: #0f172a; }}
  .meta {{ color: #64748b; font-size: 13px; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: collapse; margin: 14px 0 22px; font-size: 14px; }}
  th, td {{ border: 1px solid #cbd5e1; padding: 9px 12px; text-align: left; }}
  th {{ background: #f1f5f9; font-weight: 600; }}
  .gap {{ background: #fff7ed; border-left: 4px solid #ea580c; padding: 10px 14px; border-radius: 4px; }}
  .disclaimer {{ margin-top: 32px; padding: 12px 14px; background: #f8fafc; border: 1px solid #cbd5e1; font-size: 12.5px; color: #475569; border-radius: 6px; }}
</style>
</head>
<body>
  <h1>ashare-studio 诚实回测报告：{html.escape(str(detail.get('name', '')))}</h1>
  <div class="meta">Run ID: {html.escape(str(detail.get('run_id', '')))} · 生成时间: {html.escape(str(detail.get('created_at', '')))}</div>
  {gap_banner}
  <h2>一、核心绩效对比</h2>
  <table>
    <thead><tr><th>口径</th><th>年化收益</th><th>夏普比率</th><th>最大回撤</th><th>拒单数</th><th>累计交易成本</th></tr></thead>
    <tbody>
      <tr>
        <td><strong>真实规则（次日开盘/T+1/涨跌停/双边成本）</strong></td>
        <td><strong>{pct(real.get('annual_return'))}</strong></td>
        <td><strong>{num(real.get('sharpe_ratio'))}</strong></td>
        <td>{pct(real.get('max_drawdown'))}</td>
        <td>{real.get('rejection_count', 0)}</td>
        <td>¥{real.get('total_cost', 0):,.0f}</td>
      </tr>
      {naive_row}
    </tbody>
  </table>
  <h2>二、策略参数与拒单审计</h2>
  <table>
    <tbody>
      <tr><th>入选因子</th><td>{html.escape(', '.join(params.get('factor_names', [])))}</td></tr>
      <tr><th>合成方式 / 调仓频率</th><td>{html.escape(str(params.get('method', '')))} / {html.escape(str(params.get('freq', '')))} / Top-{params.get('top_n', '')}</td></tr>
      <tr><th>真实规则拒单明细</th><td>{rej_items}</td></tr>
    </tbody>
  </table>
  <div class="disclaimer"><strong>免责与合规声明：</strong>{DISCLAIMER_TEXT}</div>
</body>
</html>"""


def render_report_csv(detail: dict) -> str:
    """Render UTF-8 CSV of daily NAV curves (realistic / naive / benchmark)."""
    series = detail.get("series") or {}
    real_s = series.get("realistic") or {"dates": [], "values": []}
    naive_map = dict(zip(series.get("naive", {}).get("dates", []), series.get("naive", {}).get("values", [])))
    bench_map = dict(zip(series.get("benchmark", {}).get("dates", []), series.get("benchmark", {}).get("values", [])))

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["date", "realistic_nav", "naive_nav", "benchmark_nav"])
    for d, v in zip(real_s["dates"], real_s["values"]):
        writer.writerow([d, v, naive_map.get(d, ""), bench_map.get(d, "")])
    return "\ufeff" + buf.getvalue()
