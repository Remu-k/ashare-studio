# ashare-studio

**30 分钟跑通你的第一套诚实 A 股多因子量化工作站。**

`ashare-studio` 是开源引擎 [`ashare-bt`](https://github.com/Remu-k/ashare-bt) 的全栈 Web 工作站与课程配套版本，面向希望从零掌握“防前视、防过拟合、可审计 A 股回测工程”的量化学习者。

- **零数据库安装门槛**：默认采用 Python 内置 **SQLite（WAL 模式）**，开箱即用；底层通过 SQLAlchemy 2.x 抽象，按需可配置 `ASHARE_STUDIO_DB_URL` 切换至 SQL Server 或 PostgreSQL。
- **10 秒离线教学 / 30 分钟真实上手向导**：
  - 方案 A：10 秒离线生成合成 A 股面板（含涨跌停、停牌、ST、PIT 财报延迟）并自动跑出首份「理想 vs 真实」A/B 对比图；
  - 方案 B：自由接入 AKShare（免费免 Token）或个人 Tushare Pro Token，拉取精简沪深 300 样本建库。
- **5 页模块化新手工作站**（100% 离线静态资源，零外部 CDN 依赖）：
  1. `① 向导与数据` — 一键初始化、最小数据集采集、环境自检与脱敏诊断包导出
  2. `② 因子研究` — MAD / Z-Score / 中性化、Newey-West HAC、五分组单调性、Fama-MacBeth
  3. `③ 多因子组合` — 等权 / 历史 RankIC / Max-ICIR（严格 `shift(horizon+1)` 防前视）、Top-N 与权重截断
  4. `④ 诚实回测` — 次日开盘撮合、T+1、板块日期化涨跌停、印花税减半、理想 vs 真实 A/B 水分拆解与拒单账本
  5. `⑤ 体检与报告` — Deflated Sharpe 过拟合体检器、财报 PIT 前视实测、一键导出 HTML / CSV 合规报告
- **跨平台一键运行**：Windows 自检启动器 `start_studio.bat` + macOS/Linux/Win 通用 `docker compose up`。

> **免责与合规声明**：本软件及配套课程材料仅供量化工程架构学习与统计方法研究使用，不构成任何证券投资建议，不提供任何选股信号或收益承诺，也不附带任何真实行情数据（采集真实行情须使用您本人的合法访问方式与 Token）。

---

## 快速开始

### 方式一：本地 Python 启动（推荐纯英文路径虚拟环境）

```bash
# 建议在纯英文路径创建虚拟环境（避免 Windows 中文路径下的 OpenSSL DLL 问题）
python -m venv C:\venvs\ashare-studio
C:\venvs\ashare-studio\Scripts\activate

pip install -e ../ashare-bt
pip install -e ".[all]"

# 1. 环境自检
ashare-studio selftest

# 2. 启动 Web 工作站并自动打开浏览器（默认 http://127.0.0.1:8080）
ashare-studio serve --open
```

Windows 用户也可直接双击 [`start_studio.bat`](start_studio.bat)。

### 方式二：Docker Compose 一键启动（macOS / Linux / Windows）

```bash
docker compose up --build
# 浏览器打开 http://127.0.0.1:8080
```

---

## 课程结构与排查文档

- 课程 30 讲源码与 Git Tag 规划：[`COURSE_MAP.md`](COURSE_MAP.md)
- 常见 10 类安装/运行问题与脱敏诊断包导出：[`TROUBLESHOOTING.md`](TROUBLESHOOTING.md)
