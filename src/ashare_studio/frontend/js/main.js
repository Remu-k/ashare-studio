// Lightweight Vue 3 app shell wiring the 5 modular workstation pages
import { apiGet, ensureSession } from "./api.js";
import WizardPage from "./pages/wizard.js";
import FactorsPage from "./pages/factors.js";
import PortfolioPage from "./pages/portfolio.js";
import BacktestPage from "./pages/backtest.js";
import ReportPage from "./pages/report.js";

const PAGES = [
  { key: "wizard", num: "1", title: "向导与数据", desc: "10 秒离线教学向导 · 最小真实行情采集 · 环境自检" },
  { key: "factors", num: "2", title: "因子研究", desc: "MAD / Z-Score / 中性化 · Newey-West HAC · 五分组与 Fama-MacBeth" },
  { key: "portfolio", num: "3", title: "多因子组合", desc: "等权 / RankIC / Max-ICIR 合成（严格 shift horizon+1）· Top-N 权重约束" },
  { key: "backtest", num: "4", title: "诚实回测", desc: "次日开盘撮合 · T+1 / 板块涨跌停 / 印花税减半 · 理想 vs 真实 A/B 水分对比" },
  { key: "report", num: "5", title: "体检与报告", desc: "Deflated Sharpe 过拟合体检 · 财报 PIT 偏差实测 · 一键导出 HTML/CSV" },
];

const app = Vue.createApp({
  components: {
    WizardPage,
    FactorsPage,
    PortfolioPage,
    BacktestPage,
    ReportPage,
  },
  data() {
    return {
      pages: PAGES,
      activeTab: "wizard",
      health: { version: "0.1.0", backend: "sqlite", disclaimer: "" },
      summary: {},
      pendingBacktestConfig: null,
      latestRunId: null,
    };
  },
  computed: {
    currentPage() {
      return this.pages.find((p) => p.key === this.activeTab) || this.pages[0];
    },
  },
  async mounted() {
    try {
      await ensureSession();
      this.health = await apiGet("/api/health");
      await this.refreshSummary();
    } catch (e) {
      ElementPlus.ElMessage.error(`连接本地服务失败：${e.message}`);
    }
  },
  methods: {
    async refreshSummary(runId = null) {
      try {
        this.summary = await apiGet("/api/dataset/summary");
        if (runId) this.latestRunId = runId;
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    navigate(tab) {
      this.activeTab = tab;
    },
    onApplyAndBacktest(cfg) {
      this.pendingBacktestConfig = cfg;
      this.activeTab = "backtest";
    },
  },
});

app.use(ElementPlus, { locale: window.ElementPlusLocaleZhCn });
app.mount("#app");
