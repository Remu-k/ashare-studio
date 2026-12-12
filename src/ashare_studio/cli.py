"""CLI entrypoints for ashare-studio (serve, selftest, wizard-demo, export-diag, config-tushare)."""

from __future__ import annotations

import argparse
import getpass
import json
import threading
import time
import webbrowser
from pathlib import Path

import uvicorn

from ashare_studio.app import _upsert_env_key, create_app
from ashare_studio.backtest_service import run_honest_backtest
from ashare_studio.config import StudioSettings
from ashare_studio.data_pipeline import init_demo_dataset
from ashare_studio.db import create_studio_engine
from ashare_studio.diagnostics import build_support_bundle, run_selftest
from ashare_studio.factor_engine import compute_and_test_all_factors
from ashare_studio.repository import StudioRepository


def cmd_selftest() -> int:
    report = run_selftest()
    print(f"ashare-studio v{report['version']} 环境自检 | 结果: {report['overall'].upper()}")
    print(f"平台: {report['platform']} | 数据库后端: {report['backend']} | 数据目录: {report['data_dir_redacted']}")
    for c in report["checks"]:
        print(f"  [{c['status'].upper():4s}] {c['name']:15s}: {c['detail']}")
        if c["status"] in ("warn", "fail"):
            print(f"         建议: {c['advice']}")
    return 0 if report["overall"] == "ok" else 1


def cmd_export_diag(output: str) -> int:
    cfg = StudioSettings.from_env()
    eng = create_studio_engine(cfg.db_url)
    try:
        repo = StudioRepository(eng)
        bundle = build_support_bundle(cfg, repo)
    finally:
        eng.dispose()
    out_path = Path(output)
    out_path.write_text(json.dumps(bundle, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[OK] 已导出脱敏诊断包: {out_path.resolve()}")
    return 0


def cmd_wizard_demo() -> int:
    cfg = StudioSettings.from_env()
    eng = create_studio_engine(cfg.db_url)
    try:
        repo = StudioRepository(eng)
        info = init_demo_dataset(repo, progress_cb=lambda p, m: print(f"[{p:3d}%] {m}"))
        compute_and_test_all_factors(repo, horizon=20, progress_cb=lambda p, m: print(f"[{p:3d}%] {m}"))
        bt = run_honest_backtest(
            repo,
            name="CLI 一键演示 A/B 基准回测",
            factor_names=["rev_5d", "low_vol_20d", "roe_pit"],
            method="equal",
            top_n=10,
            freq="W",
            compare_ab=True,
        )
        s_r = bt["summary"]["realistic"]
        s_n = bt["summary"]["naive"]
        print("\n=== ashare-studio 一键体验完成 ===")
        print(f"数据规模: {info['stocks']} 股 / {info['bars']:,} 条日线 / {info['financials']} 条 PIT 财报")
        print(f"理想回测年化: {s_n['annual_return']:+.2%} | 真实规则年化: {s_r['annual_return']:+.2%}")
        print(f"水分差: {bt['summary']['phantom_alpha_gap']:+.2%}/年 | 拒单数: {s_r['rejection_count']}")
    finally:
        eng.dispose()
    return 0


def cmd_config_tushare(env_file: str) -> int:
    print("配置您本人的 Tushare Pro Token（输入自动隐藏，不会打印明文）：")
    tok = getpass.getpass("TUSHARE_TOKEN: ").strip()
    if not tok:
        print("已取消：Token 为空。")
        return 1
    env_path = Path(env_file)
    _upsert_env_key(env_path, "TUSHARE_TOKEN", tok)
    print(f"[OK] 已安全写入 {env_path.resolve()}（请确认 .env 已在 .gitignore 中）。")
    return 0


def cmd_serve(host: str, port: int, open_browser: bool) -> int:
    cfg = StudioSettings.from_env()
    app_instance = create_app(cfg)
    url = f"http://{host}:{port}"
    print(f"启动 {cfg.app_title} -> {url}（数据库后端: {cfg.backend_name}）")
    if open_browser:
        def _open():
            time.sleep(1.2)
            webbrowser.open(url)
        threading.Thread(target=_open, daemon=True).start()
    uvicorn.run(app_instance, host=host, port=port, log_level="info")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="ashare-studio",
        description="Lightweight A-share quantitative workstation CLI.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_srv = sub.add_parser("serve", help="Start the local Web workstation.")
    p_srv.add_argument("--host", default="127.0.0.1")
    p_srv.add_argument("--port", type=int, default=8080)
    p_srv.add_argument("--open", action="store_true", help="Open browser automatically.")

    sub.add_parser("selftest", help="Run environment & database self-check.")

    p_diag = sub.add_parser("export-diag", help="Export sanitized support diagnostic JSON.")
    p_diag.add_argument("--output", default="studio_diagnostics.json")

    sub.add_parser("wizard-demo", help="Initialize offline demo dataset + factors + A/B backtest.")

    p_ts = sub.add_parser("config-tushare", help="Safely save TUSHARE_TOKEN into .env.")
    p_ts.add_argument("--env-file", default=".env")

    args = parser.parse_args(argv)
    if args.command == "serve":
        return cmd_serve(args.host, args.port, args.open)
    if args.command == "selftest":
        return cmd_selftest()
    if args.command == "export-diag":
        return cmd_export_diag(args.output)
    if args.command == "wizard-demo":
        return cmd_wizard_demo()
    if args.command == "config-tushare":
        return cmd_config_tushare(args.env_file)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
