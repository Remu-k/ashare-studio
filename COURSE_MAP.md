# 课程章节与源码模块映射表（Course Syllabus Map）

> 本表将《从零搭建防前视 A 股多因子回测系统》课程拆分为 6 个模块（30 讲），每个里程碑可打独立 `git tag`（如 `lesson-05`），方便学员 `git checkout` 随时对齐任意一讲的代码状态。

| 章节模块 | 建议课时 | 对应核心文件 | 建议 Git Tag | 学员本阶段产出 |
|---|---|---|---|---|
| **M1 · 环境避坑与零门槛架构** | 第 1–4 讲 | `config.py`, `diagnostics.py`, `start_studio.bat`, `Dockerfile` | `lesson-04` | 跑通 `ashare-studio selftest` 与 10 秒离线向导 |
| **M2 · 数据库抽象与数据采集** | 第 5–9 讲 | `db.py`, `repository.py`, `data_pipeline.py` | `lesson-09` | SQLite WAL 建库、防前视 PIT 财报表、AKShare/Tushare 最小集入库 |
| **M3 · 因子预处理与统计三重检验** | 第 10–15 讲 | `factor_engine.py`, `ashare_bt/factors.py` | `lesson-15` | 理解为什么传统 ICIR 虚高、掌握 Newey-West HAC / 五分组 / Fama-MacBeth |
| **M4 · 防前视多因子合成与组合约束** | 第 16–19 讲 | `backtest_service.py`, `ashare_bt/portfolio.py` | `lesson-19` | 实现 `shift(horizon+1)` 动态 IC/ICIR 加权与权重上限截断 |
| **M5 · 诚实 A 股事件驱动回测与 A/B 拆解** | 第 20–25 讲 | `ashare_bt/engine.py`, `ashare_bt/rules.py`, `backtest_service.py` | `lesson-25` | 完整实现次日开盘、T+1、日期化涨跌停与印花税减半，输出水分差与拒单账本 |
| **M6 · 防过拟合体检、Web 工作站与交付** | 第 26–30 讲 | `app.py`, `security.py`, `frontend/js/pages/*.js` | `lesson-30` | 掌握 Deflated Sharpe / PIT 偏差体检、FastAPI lifespan 安全架构与离线 HTML/CSV 报告导出 |
