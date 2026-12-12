// Page 4: 诚实回测 (Realistic vs Naive A/B toggle, ECharts NAV+Drawdown, Rejection Ledger, Trades)
import { apiGet, apiPost, fmtNum, fmtPct } from "../api.js";
import { renderBacktestNavChart, renderRejectionChart } from "../charts.js";

export default {
  name: "BacktestPage",
  props: ["pendingConfig", "initialRunId"],
  emits: ["refresh-summary", "clear-pending"],
  data() {
    return {
      runs: [],
      selectedRunId: "",
      detail: null,
      running: false,
      form: {
        name: "",
        factor_names: ["rev_5d", "low_vol_20d", "roe_pit"],
        method: "equal",
        top_n: 10,
        freq: "W",
        weighting: "equal",
        max_weight: 0.15,
        size_exclude_quantile: 0.20,
        exclude_st: true,
        initial_cash: 1000000,
        compare_ab: true,
      },
    };
  },
  computed: {
    realStats() {
      return this.detail?.summary?.realistic || {};
    },
    naiveStats() {
      return this.detail?.summary?.naive || null;
    },
    phantomGap() {
      return this.detail?.summary?.phantom_alpha_gap;
    },
    recentTrades() {
      return this.detail?.summary?.recent_trades || [];
    },
  },
  async mounted() {
    if (this.pendingConfig) {
      Object.assign(this.form, this.pendingConfig);
      this.$emit("clear-pending");
      await this.runNow();
    } else {
      await this.loadRuns(this.initialRunId);
    }
  },
  methods: {
    fmtNum,
    fmtPct,
    async loadRuns(preferId = null) {
      try {
        this.runs = await apiGet("/api/backtests");
        const target = preferId || (this.runs[0] && this.runs[0].run_id);
        if (target) await this.selectRun(target);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async selectRun(runId) {
      this.selectedRunId = runId;
      try {
        this.detail = await apiGet(`/api/backtests/${encodeURIComponent(runId)}`);
        this.$nextTick(() => {
          renderBacktestNavChart(this.$refs.navChart, this.detail);
          renderRejectionChart(this.$refs.rejChart, this.realStats.rejection_breakdown);
        });
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async runNow() {
      this.running = true;
      try {
        const res = await apiPost("/api/backtests/run", this.form);
        this.detail = res;
        this.selectedRunId = res.run_id;
        this.$emit("refresh-summary");
        await this.loadRuns(res.run_id);
        ElementPlus.ElMessage.success("回测执行完成！");
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.running = false;
      }
    },
  },
  template: `
    <div>
      <div class="panel-card">
        <div class="panel-title">
          <span>诚实 A 股回测控制台（次日开盘撮合 · T+1 · 板块涨跌停 · 日期化印花税）</span>
          <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
            <el-select v-model="selectedRunId" placeholder="切换历史回测记录" size="small" style="width:260px;" @change="selectRun">
              <el-option v-for="r in runs" :key="r.run_id" :value="r.run_id" :label="r.name + ' (' + r.run_id.slice(3, 18) + ')'" />
            </el-select>
            <el-switch v-model="form.compare_ab" active-text="开启理想回测 A/B 对照" />
            <el-button type="primary" size="small" :loading="running" @click="runNow">执行新回测</el-button>
          </div>
        </div>
        <div style="display:flex; gap:14px; flex-wrap:wrap; align-items:center; font-size:13px; color:#475569;">
          <span>当前策略：<strong>{{ form.factor_names.join(' + ') }}</strong></span>
          <span>合成：{{ form.method }}</span>
          <span>频率：
            <el-radio-group v-model="form.freq" size="small">
              <el-radio-button value="W">周频</el-radio-button>
              <el-radio-button value="M">月频</el-radio-button>
              <el-radio-button value="Q">季频</el-radio-button>
            </el-radio-group>
          </span>
          <span>Top-N：<el-input-number v-model="form.top_n" :min="3" :max="40" size="small" style="width:98px;" /></span>
          <span>初始资金：<el-input-number v-model="form.initial_cash" :min="100000" :max="50000000" :step="100000" size="small" style="width:140px;" /></span>
        </div>
      </div>

      <div v-if="detail">
        <div class="kpi-grid">
          <div class="kpi-card">
            <div class="kpi-label">真实规则年化收益</div>
            <div class="kpi-value" :class="realStats.annual_return >= 0 ? 'pos' : 'neg'">{{ fmtPct(realStats.annual_return) }}</div>
            <div class="kpi-sub">理想对照：{{ naiveStats ? fmtPct(naiveStats.annual_return) : '未开启' }}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">真实夏普比率 / 波动</div>
            <div class="kpi-value">{{ fmtNum(realStats.sharpe_ratio) }}</div>
            <div class="kpi-sub">年化波动 {{ fmtPct(realStats.annual_volatility) }} · 换手 {{ fmtNum(realStats.annual_turnover) }}x</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">最大回撤 / 累计成本</div>
            <div class="kpi-value neg">{{ fmtPct(realStats.max_drawdown) }}</div>
            <div class="kpi-sub">佣金+滑点+印花税 ¥{{ Math.round(realStats.total_cost || 0).toLocaleString() }}</div>
          </div>
          <div class="kpi-card">
            <div class="kpi-label">A/B 虚高水分差 / 拒单数</div>
            <div class="kpi-value warn">{{ phantomGap !== null && phantomGap !== undefined ? fmtPct(phantomGap) : '-' }}</div>
            <div class="kpi-sub">成交 {{ realStats.trade_count || 0 }} 笔 · 真实拒单 {{ realStats.rejection_count || 0 }} 笔</div>
          </div>
        </div>

        <div class="panel-card">
          <div class="panel-title">
            <span>{{ detail.name }} · 累计净值 A/B 对比与动态回撤</span>
            <el-tag type="danger" v-if="phantomGap > 0.03" size="small">理想回测存在显著虚高水分（{{ fmtPct(phantomGap) }}/年）</el-tag>
          </div>
          <div ref="navChart" class="chart-box"></div>
        </div>

        <div class="two-col" style="grid-template-columns: 1fr 1.45fr;">
          <div class="panel-card">
            <div class="panel-title"><span>真实 A 股交易规则拒单归因</span></div>
            <div ref="rejChart" class="chart-box-sm"></div>
          </div>
          <div class="panel-card">
            <div class="panel-title"><span>最近成交审计账本（信号日 vs 次日开盘成交日）</span></div>
            <el-table :data="recentTrades" size="small" border max-height="290" style="width:100%;">
              <el-table-column prop="signal_date" label="信号日" width="88" />
              <el-table-column prop="date" label="成交日" width="88" />
              <el-table-column prop="code" label="代码" width="86" />
              <el-table-column prop="side" label="方向" width="52" />
              <el-table-column prop="shares" label="股数" width="62" />
              <el-table-column prop="price" label="成交价" width="68" />
              <el-table-column prop="cost" label="费用(元)" min-width="72" />
            </el-table>
          </div>
        </div>
      </div>

      <div v-else class="panel-card" style="text-align:center; padding:40px; color:#64748b;">
        暂无回测记录，请先在「① 向导与数据」运行新手向导或点击上方「执行新回测」。
      </div>
    </div>
  `,
};
