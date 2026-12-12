"""Dialect-agnostic repository with chunked upserts and memory-safe bounded reads.

Design highlights:
- Chunked delete+insert inside a single transaction works identically across
  SQLite, SQL Server, and PostgreSQL without dialect-specific MERGE syntax.
- Factor reads are ALWAYS scoped by ``factor_name`` (and optional date range),
  preventing full-table scans / MemoryError on large panels.
"""

from __future__ import annotations

import json
from datetime import date, datetime, timezone
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import delete, func, insert, select
from sqlalchemy.engine import Engine

from ashare_studio.db import (
    backtest_nav,
    backtest_run,
    benchmark_bar,
    daily_bar,
    dataset_meta,
    dim_stock,
    factor_test,
    factor_value,
    financial_pit,
    init_schema,
)


def _to_py_date(v: Any) -> date | None:
    if v is None:
        return None
    try:
        if pd.isna(v):
            return None
    except (TypeError, ValueError):
        pass
    if isinstance(v, pd.Timestamp):
        return v.date()
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    ts = pd.to_datetime(v, errors="coerce")
    return None if pd.isna(ts) else ts.date()


def _to_float(v: Any) -> float | None:
    if v is None:
        return None
    try:
        f = float(v)
        return None if not np.isfinite(f) else f
    except (TypeError, ValueError):
        return None


def _json_safe(obj: Any) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        return {str(k): _json_safe(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_json_safe(v) for v in obj]
    if isinstance(obj, (np.floating, float)):
        f = float(obj)
        return None if not np.isfinite(f) else f
    if isinstance(obj, (np.integer, int)):
        return int(obj)
    if isinstance(obj, (np.bool_, bool)):
        return bool(obj)
    if isinstance(obj, (pd.Timestamp, datetime, date)):
        return obj.isoformat()
    return obj


class StudioRepository:
    """Unified storage repository backing all ashare-studio services."""

    def __init__(self, engine: Engine):
        self.engine = engine
        init_schema(self.engine)

    # ------------------------------------------------------------------ Meta
    def set_meta(self, key: str, value: str) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        with self.engine.begin() as conn:
            conn.execute(delete(dataset_meta).where(dataset_meta.c.key == key))
            conn.execute(insert(dataset_meta), {"key": key, "value": value, "updated_at": now})

    def get_meta(self) -> dict[str, str]:
        with self.engine.connect() as conn:
            rows = conn.execute(select(dataset_meta.c.key, dataset_meta.c.value)).fetchall()
        return {str(k): str(v) for k, v in rows}

    # ------------------------------------------------------------------ Clear
    def clear_market_data(self) -> None:
        """Reset market, factor, and backtest tables before switching datasets."""
        with self.engine.begin() as conn:
            for tbl in (
                backtest_nav,
                backtest_run,
                factor_test,
                factor_value,
                financial_pit,
                benchmark_bar,
                daily_bar,
                dim_stock,
            ):
                conn.execute(delete(tbl))

    # ------------------------------------------------------------------ Stocks & Bars
    def upsert_stocks(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        records = []
        for r in df.itertuples(index=False):
            records.append(
                {
                    "code": str(r.code),
                    "name": str(getattr(r, "name", "") or ""),
                    "industry": str(getattr(r, "industry", "") or ""),
                    "board": str(getattr(r, "board", "main") or "main"),
                    "is_st": bool(getattr(r, "is_st", False)),
                    "list_date": _to_py_date(getattr(r, "list_date", None)),
                    "delist_date": _to_py_date(getattr(r, "delist_date", None)),
                }
            )
        codes = [rec["code"] for rec in records]
        with self.engine.begin() as conn:
            for i in range(0, len(codes), 400):
                conn.execute(delete(dim_stock).where(dim_stock.c.code.in_(codes[i : i + 400])))
            for i in range(0, len(records), 500):
                conn.execute(insert(dim_stock), records[i : i + 500])
        return len(records)

    def upsert_bars(self, df: pd.DataFrame, *, chunk_size: int = 2000) -> int:
        if df.empty:
            return 0
        work = df.copy()
        work["date"] = pd.to_datetime(work["date"]).dt.date
        work["code"] = work["code"].astype(str)
        work = work.sort_values(["code", "date"]).drop_duplicates(subset=["date", "code"], keep="last")
        codes = work["code"].unique().tolist()
        min_d, max_d = work["date"].min(), work["date"].max()

        records = [
            {
                "date": r.date,
                "code": r.code,
                "open": _to_float(getattr(r, "open", r.close)) or _to_float(r.close) or 0.0,
                "high": _to_float(getattr(r, "high", r.close)) or _to_float(r.close) or 0.0,
                "low": _to_float(getattr(r, "low", r.close)) or _to_float(r.close) or 0.0,
                "close": _to_float(r.close) or 0.0,
                "pre_close": _to_float(getattr(r, "pre_close", None)),
                "volume": _to_float(getattr(r, "volume", 0.0)) or 0.0,
                "amount": _to_float(getattr(r, "amount", 0.0)) or 0.0,
                "total_mv": _to_float(getattr(r, "total_mv", None)),
                "is_st": bool(getattr(r, "is_st", False)),
            }
            for r in work.itertuples(index=False)
        ]

        with self.engine.begin() as conn:
            for i in range(0, len(codes), 300):
                conn.execute(
                    delete(daily_bar).where(
                        daily_bar.c.code.in_(codes[i : i + 300]),
                        daily_bar.c.date >= min_d,
                        daily_bar.c.date <= max_d,
                    )
                )
            for i in range(0, len(records), chunk_size):
                conn.execute(insert(daily_bar), records[i : i + chunk_size])
        return len(records)

    def upsert_benchmark(self, series: pd.Series, code: str = "000300.SH") -> int:
        if series.empty:
            return 0
        records = [
            {"date": _to_py_date(idx), "code": code, "close": float(val)}
            for idx, val in series.dropna().items()
            if _to_py_date(idx) is not None and np.isfinite(float(val))
        ]
        if not records:
            return 0
        dates = [r["date"] for r in records]
        with self.engine.begin() as conn:
            conn.execute(
                delete(benchmark_bar).where(
                    benchmark_bar.c.code == code,
                    benchmark_bar.c.date >= min(dates),
                    benchmark_bar.c.date <= max(dates),
                )
            )
            for i in range(0, len(records), 1000):
                conn.execute(insert(benchmark_bar), records[i : i + 1000])
        return len(records)

    def upsert_financials(self, df: pd.DataFrame) -> int:
        if df.empty:
            return 0
        work = df.copy()
        work["code"] = work["code"].astype(str)
        work["end_date"] = pd.to_datetime(work["end_date"]).dt.date
        work["ann_date"] = pd.to_datetime(work["ann_date"]).dt.date
        work = work.drop_duplicates(subset=["code", "end_date"], keep="last")
        codes = work["code"].unique().tolist()
        records = [
            {
                "code": r.code,
                "end_date": r.end_date,
                "ann_date": r.ann_date,
                "roe": _to_float(getattr(r, "roe", None)),
                "profit_growth": _to_float(getattr(r, "profit_growth", None)),
                "ep": _to_float(getattr(r, "ep", None)),
            }
            for r in work.itertuples(index=False)
        ]
        with self.engine.begin() as conn:
            for i in range(0, len(codes), 300):
                conn.execute(delete(financial_pit).where(financial_pit.c.code.in_(codes[i : i + 300])))
            for i in range(0, len(records), 1000):
                conn.execute(insert(financial_pit), records[i : i + 1000])
        return len(records)

    def load_stocks(self) -> pd.DataFrame:
        with self.engine.connect() as conn:
            rows = conn.execute(select(dim_stock).order_by(dim_stock.c.code)).mappings().all()
        return pd.DataFrame(rows)

    def load_bars(
        self,
        *,
        start_date: str | date | None = None,
        end_date: str | date | None = None,
        codes: list[str] | None = None,
    ) -> pd.DataFrame:
        stmt = select(daily_bar).order_by(daily_bar.c.date, daily_bar.c.code)
        if start_date is not None:
            stmt = stmt.where(daily_bar.c.date >= _to_py_date(start_date))
        if end_date is not None:
            stmt = stmt.where(daily_bar.c.date <= _to_py_date(end_date))
        if codes:
            stmt = stmt.where(daily_bar.c.code.in_(codes))
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        if not rows:
            return pd.DataFrame(
                columns=["date", "code", "open", "high", "low", "close", "pre_close", "volume", "amount", "total_mv", "is_st"]
            )
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        return df

    def load_benchmark(self, code: str = "000300.SH") -> pd.Series:
        stmt = (
            select(benchmark_bar.c.date, benchmark_bar.c.close)
            .where(benchmark_bar.c.code == code)
            .order_by(benchmark_bar.c.date)
        )
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).fetchall()
        if not rows:
            return pd.Series(dtype=float, name="benchmark")
        dates = pd.to_datetime([r[0] for r in rows])
        vals = [float(r[1]) for r in rows]
        return pd.Series(vals, index=dates, name="benchmark")

    def load_financials(self) -> pd.DataFrame:
        with self.engine.connect() as conn:
            rows = conn.execute(
                select(financial_pit).order_by(financial_pit.c.code, financial_pit.c.end_date)
            ).mappings().all()
        if not rows:
            return pd.DataFrame(columns=["code", "end_date", "ann_date", "roe", "profit_growth", "ep"])
        df = pd.DataFrame(rows)
        df["end_date"] = pd.to_datetime(df["end_date"])
        df["ann_date"] = pd.to_datetime(df["ann_date"])
        return df

    # ------------------------------------------------------------------ Factors (Bounded & Memory-Safe)
    def replace_factor_values(self, factor_name: str, df: pd.DataFrame, *, chunk_size: int = 3000) -> int:
        if df.empty:
            return 0
        work = df.copy()
        work["date"] = pd.to_datetime(work["date"]).dt.date
        work["code"] = work["code"].astype(str)
        work = work.drop_duplicates(subset=["date", "code"], keep="last")
        records = [
            {
                "factor_name": factor_name,
                "date": r.date,
                "code": r.code,
                "raw_value": _to_float(getattr(r, "raw_value", r.value)),
                "value": _to_float(r.value),
            }
            for r in work.itertuples(index=False)
            if _to_float(r.value) is not None
        ]
        with self.engine.begin() as conn:
            conn.execute(delete(factor_value).where(factor_value.c.factor_name == factor_name))
            for i in range(0, len(records), chunk_size):
                conn.execute(insert(factor_value), records[i : i + chunk_size])
        return len(records)

    def load_factor_values(
        self,
        factor_name: str,
        *,
        start_date: str | date | None = None,
        end_date: str | date | None = None,
    ) -> pd.DataFrame:
        """Strictly scoped single-factor load (prevents multi-factor full-table MemoryError)."""
        stmt = (
            select(factor_value.c.date, factor_value.c.code, factor_value.c.value)
            .where(factor_value.c.factor_name == factor_name)
            .order_by(factor_value.c.date, factor_value.c.code)
        )
        if start_date is not None:
            stmt = stmt.where(factor_value.c.date >= _to_py_date(start_date))
        if end_date is not None:
            stmt = stmt.where(factor_value.c.date <= _to_py_date(end_date))
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).fetchall()
        if not rows:
            return pd.DataFrame(columns=["date", "code", "value"])
        df = pd.DataFrame(rows, columns=["date", "code", "value"])
        df["date"] = pd.to_datetime(df["date"])
        return df

    def save_factor_test(self, factor_name: str, horizon: int, report: dict) -> None:
        ic = report.get("ic", {})
        fm = report.get("fama_macbeth", {})
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        rec = {
            "factor_name": factor_name,
            "horizon": int(horizon),
            "rankic_mean": _to_float(ic.get("RankIC_mean")),
            "ic_mean": _to_float(ic.get("IC_mean")),
            "icir_trad": _to_float(ic.get("ICIR_traditional")),
            "icir_hac": _to_float(ic.get("ICIR_HAC")),
            "tstat_hac": _to_float(ic.get("t_stat_HAC")),
            "fm_tstat": _to_float(fm.get("t_stat")),
            "long_short": _to_float(report.get("long_short_return")),
            "n_periods": int(ic.get("n_periods", 0) or 0),
            "report_json": json.dumps(_json_safe(report), ensure_ascii=False),
            "updated_at": now,
        }
        with self.engine.begin() as conn:
            conn.execute(
                delete(factor_test).where(
                    factor_test.c.factor_name == factor_name,
                    factor_test.c.horizon == int(horizon),
                )
            )
            conn.execute(insert(factor_test), rec)

    def list_factor_tests(self) -> list[dict]:
        stmt = select(factor_test).order_by(factor_test.c.factor_name, factor_test.c.horizon)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        out = []
        for r in rows:
            item = dict(r)
            item["report"] = json.loads(item.pop("report_json") or "{}")
            if isinstance(item.get("updated_at"), datetime):
                item["updated_at"] = item["updated_at"].isoformat()
            out.append(_json_safe(item))
        return out

    # ------------------------------------------------------------------ Backtest Runs
    def save_backtest_run(
        self,
        run_id: str,
        name: str,
        mode: str,
        params: dict,
        summary: dict,
        nav_series: dict[str, pd.Series],
    ) -> None:
        now = datetime.now(timezone.utc).replace(tzinfo=None)
        nav_records = []
        for sname, ser in nav_series.items():
            if ser is None or len(ser) == 0:
                continue
            base = float(ser.iloc[0]) if float(ser.iloc[0]) != 0 else 1.0
            for idx, val in ser.dropna().items():
                d = _to_py_date(idx)
                f = _to_float(val)
                if d is not None and f is not None:
                    nav_records.append(
                        {"run_id": run_id, "series": sname, "date": d, "nav": f / base}
                    )
        with self.engine.begin() as conn:
            conn.execute(delete(backtest_nav).where(backtest_nav.c.run_id == run_id))
            conn.execute(delete(backtest_run).where(backtest_run.c.run_id == run_id))
            conn.execute(
                insert(backtest_run),
                {
                    "run_id": run_id,
                    "name": name,
                    "mode": mode,
                    "params_json": json.dumps(_json_safe(params), ensure_ascii=False),
                    "summary_json": json.dumps(_json_safe(summary), ensure_ascii=False),
                    "created_at": now,
                },
            )
            for i in range(0, len(nav_records), 2000):
                conn.execute(insert(backtest_nav), nav_records[i : i + 2000])

    def list_backtest_runs(self, limit: int = 30) -> list[dict]:
        stmt = select(backtest_run).order_by(backtest_run.c.created_at.desc()).limit(limit)
        with self.engine.connect() as conn:
            rows = conn.execute(stmt).mappings().all()
        out = []
        for r in rows:
            item = {
                "run_id": r["run_id"],
                "name": r["name"],
                "mode": r["mode"],
                "params": json.loads(r["params_json"] or "{}"),
                "summary": json.loads(r["summary_json"] or "{}"),
                "created_at": r["created_at"].isoformat() if isinstance(r["created_at"], datetime) else str(r["created_at"]),
            }
            out.append(_json_safe(item))
        return out

    def get_backtest_detail(self, run_id: str) -> dict | None:
        with self.engine.connect() as conn:
            row = conn.execute(
                select(backtest_run).where(backtest_run.c.run_id == run_id)
            ).mappings().first()
            if row is None:
                return None
            nav_rows = conn.execute(
                select(backtest_nav.c.series, backtest_nav.c.date, backtest_nav.c.nav)
                .where(backtest_nav.c.run_id == run_id)
                .order_by(backtest_nav.c.series, backtest_nav.c.date)
            ).fetchall()

        series_map: dict[str, dict[str, list]] = {}
        for sname, d, nav in nav_rows:
            bucket = series_map.setdefault(str(sname), {"dates": [], "values": []})
            bucket["dates"].append(d.isoformat() if isinstance(d, date) else str(d))
            bucket["values"].append(round(float(nav), 6))

        return _json_safe(
            {
                "run_id": row["run_id"],
                "name": row["name"],
                "mode": row["mode"],
                "params": json.loads(row["params_json"] or "{}"),
                "summary": json.loads(row["summary_json"] or "{}"),
                "created_at": row["created_at"].isoformat() if isinstance(row["created_at"], datetime) else str(row["created_at"]),
                "series": series_map,
            }
        )

    # ------------------------------------------------------------------ Overview Stats
    def get_dataset_summary(self) -> dict:
        with self.engine.connect() as conn:
            n_stocks = int(conn.execute(select(func.count()).select_from(dim_stock)).scalar() or 0)
            n_bars, min_d, max_d = conn.execute(
                select(func.count(), func.min(daily_bar.c.date), func.max(daily_bar.c.date))
            ).fetchone()
            n_fin = int(conn.execute(select(func.count()).select_from(financial_pit)).scalar() or 0)
            n_factors = int(
                conn.execute(select(func.count(func.distinct(factor_value.c.factor_name)))).scalar() or 0
            )
            n_factor_rows = int(conn.execute(select(func.count()).select_from(factor_value)).scalar() or 0)
            n_runs = int(conn.execute(select(func.count()).select_from(backtest_run)).scalar() or 0)

        meta = self.get_meta()
        return {
            "stock_count": n_stocks,
            "bar_count": int(n_bars or 0),
            "financial_count": n_fin,
            "factor_count": n_factors,
            "factor_row_count": n_factor_rows,
            "backtest_count": n_runs,
            "date_start": min_d.isoformat() if isinstance(min_d, date) else None,
            "date_end": max_d.isoformat() if isinstance(max_d, date) else None,
            "dataset_mode": meta.get("dataset_mode", "empty"),
            "dataset_label": meta.get("dataset_label", "尚未初始化数据"),
        }
