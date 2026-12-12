// Page 1: 向导与数据 (30-min onboarding wizard, real minimal dataset, Tushare config, selftest)
import { apiGet, apiPost } from "../api.js";

export default {
  name: "WizardPage",
  props: ["summary"],
  emits: ["refresh-all", "navigate"],
  data() {
    return {
      demoForm: { n_stocks: 50, n_days: 500, auto_pipeline: true },
      fetchForm: {
        source: "akshare",
        codesText: "600519.SH,601318.SH,600036.SH,000858.SZ,300750.SZ,000333.SZ,600276.SH,601166.SH,600900.SH,002594.SZ",
        start_date: "2021-01-01",
        auto_pipeline: true,
      },
      tokenInput: "",
      savingToken: false,
      activeTask: null,
      pollTimer: null,
      selftest: null,
      runningTest: false,
    };
  },
  beforeUnmount() {
    if (this.pollTimer) clearInterval(this.pollTimer);
  },
  methods: {
    async startDemoWizard() {
      try {
        const job = await apiPost("/api/wizard/demo", this.demoForm);
        this.watchTask(job);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async startRealFetch() {
      try {
        const codes = this.fetchForm.codesText
          .split(/[\s,，;；]+/)
          .map((s) => s.trim())
          .filter(Boolean);
        const job = await apiPost("/api/wizard/fetch", {
          source: this.fetchForm.source,
          codes,
          start_date: this.fetchForm.start_date,
          auto_pipeline: this.fetchForm.auto_pipeline,
        });
        this.watchTask(job);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    watchTask(job) {
      this.activeTask = job;
      if (this.pollTimer) clearInterval(this.pollTimer);
      this.pollTimer = setInterval(async () => {
        try {
          const latest = await apiGet(`/api/tasks/${job.task_id}`);
          this.activeTask = latest;
          if (latest.status === "done" || latest.status === "failed") {
            clearInterval(this.pollTimer);
            this.pollTimer = null;
            if (latest.status === "done") {
              ElementPlus.ElMessage.success("初始化完成！已可前往因子研究与诚实回测查看结果。");
              this.$emit("refresh-all", latest.result?.first_run_id || null);
            } else {
              ElementPlus.ElMessage.error(latest.error || "任务执行失败");
            }
          }
        } catch (e) {
          clearInterval(this.pollTimer);
          this.pollTimer = null;
        }
      }, 600);
    },
    async saveTushareToken() {
      if (!this.tokenInput.trim()) return;
      this.savingToken = true;
      try {
        const res = await apiPost("/api/config/tushare", { token: this.tokenInput.trim() });
        this.tokenInput = "";
        ElementPlus.ElMessage.success(res.message);
        this.$emit("refresh-all");
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.savingToken = false;
      }
    },
    async runSelftest() {
      this.runningTest = true;
      try {
        this.selftest = await apiGet("/api/selftest");
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.runningTest = false;
      }
    },
    downloadSupportBundle() {
      window.open("/api/support-bundle", "_blank");
    },
  },
  template: `
    <div>
      <div class="kpi-grid">
        <div class="kpi-card">
          <div class="kpi-label">当前存储后端</div>
          <div class="kpi-value">{{ (summary.backend || 'sqlite').toUpperCase() }}</div>
          <div class="kpi-sub">零 SQL Server 依赖 · WAL 模式</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">本地行情覆盖</div>
          <div class="kpi-value">{{ summary.stock_count || 0 }} 股</div>
          <div class="kpi-sub">{{ (summary.bar_count || 0).toLocaleString() }} 条日线</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">行情时间区间</div>
          <div class="kpi-value" style="font-size:16px; padding-top:6px;">
            {{ summary.date_start ? (summary.date_start + ' ~ ' + summary.date_end) : '未初始化' }}
          </div>
          <div class="kpi-sub">{{ summary.dataset_label || '请运行下方新手向导' }}</div>
        </div>
        <div class="kpi-card">
          <div class="kpi-label">已完成因子 / 回测</div>
          <div class="kpi-value">{{ summary.factor_count || 0 }} / {{ summary.backtest_count || 0 }}</div>
          <div class="kpi-sub">PIT 财报 {{ summary.financial_count || 0 }} 条</div>
        </div>
      </div>

      <div v-if="activeTask" class="panel-card">
        <div class="panel-title">
          <span>正在执行：{{ activeTask.title }}</span>
          <el-tag :type="activeTask.status === 'done' ? 'success' : (activeTask.status === 'failed' ? 'danger' : 'primary')">
            {{ activeTask.status === 'done' ? '已完成' : (activeTask.status === 'failed' ? '失败' : '运行中') }}
          </el-tag>
        </div>
        <el-progress :percentage="activeTask.progress || 0" :status="activeTask.status === 'failed' ? 'exception' : (activeTask.status === 'done' ? 'success' : '')" style="margin-bottom:10px;" />
        <div class="log-box">
          <div v-for="(line, idx) in activeTask.logs" :key="idx">{{ line }}</div>
        </div>
        <div v-if="activeTask.status === 'done'" style="margin-top:12px;">
          <el-button type="primary" size="small" @click="$emit('navigate', 'backtest')">立即查看首份 A/B 诚实回测图 →</el-button>
          <el-button size="small" @click="$emit('navigate', 'factors')">查看因子检验表</el-button>
        </div>
      </div>

      <div class="two-col">
        <div class="panel-card">
          <div class="panel-title">
            <span>方案 A · 10 秒离线教学向导（推荐首次体验）</span>
            <el-tag type="success" size="small">无需网络 / 无需 Token</el-tag>
          </div>
          <div class="callout-info">
            100% 本地合成含主板 / 创业板 / 科创板 / ST / 涨跌停 / 停牌及 PIT 延迟财报的 A 股面板，自动算完 7 个因子并跑出首份「理想 vs 真实」A/B 对比图。
          </div>
          <el-form label-width="120px" size="default">
            <el-form-item label="模拟股票数量">
              <el-input-number v-model="demoForm.n_stocks" :min="20" :max="100" :step="10" />
            </el-form-item>
            <el-form-item label="交易日长度">
              <el-input-number v-model="demoForm.n_days" :min="200" :max="800" :step="100" />
            </el-form-item>
            <el-form-item label="一键全链路">
              <el-switch v-model="demoForm.auto_pipeline" active-text="自动算因子并生成首份 A/B 回测" />
            </el-form-item>
          </el-form>
          <el-button type="primary" :loading="activeTask && activeTask.status === 'running'" @click="startDemoWizard">
            一键生成教学数据集并跑通回测
          </el-button>
        </div>

        <div class="panel-card">
          <div class="panel-title">
            <span>方案 B · 真实 A 股最小数据集（≤30 分钟）</span>
            <el-tag type="warning" size="small">不附带行情数据</el-tag>
          </div>
          <el-form label-width="105px" size="default">
            <el-form-item label="数据源">
              <el-radio-group v-model="fetchForm.source">
                <el-radio value="akshare">AKShare（免费免 Token）</el-radio>
                <el-radio value="tushare">Tushare Pro（自带 Token）</el-radio>
              </el-radio-group>
            </el-form-item>
            <el-form-item label="起始日期">
              <el-input v-model="fetchForm.start_date" placeholder="YYYY-MM-DD" style="width:180px;" />
            </el-form-item>
            <el-form-item label="样本代码池">
              <el-input v-model="fetchForm.codesText" type="textarea" :rows="2" placeholder="逗号分隔，如 600519.SH,000001.SZ" />
            </el-form-item>
          </el-form>
          <div style="display:flex; gap:10px; align-items:center; flex-wrap:wrap;">
            <el-button type="success" :loading="activeTask && activeTask.status === 'running'" @click="startRealFetch">
              拉取真实最小行情并建库
            </el-button>
            <span style="font-size:12px; color:#64748b;">
              Tushare Token 状态：{{ summary.has_tushare_token ? '已配置（已脱敏）' : '未配置' }}
            </span>
          </div>
          <el-divider style="margin:14px 0 10px;" />
          <div style="display:flex; gap:8px;">
            <el-input v-model="tokenInput" type="password" show-password placeholder="可选：输入您自己的 Tushare Token（仅保存至本地 .env）" size="small" />
            <el-button size="small" :loading="savingToken" @click="saveTushareToken">安全保存</el-button>
          </div>
        </div>
      </div>

      <div class="panel-card">
        <div class="panel-title">
          <span>运行环境自检与售后诊断包（自动脱敏）</span>
          <div style="display:flex; gap:8px;">
            <el-button size="small" type="primary" plain :loading="runningTest" @click="runSelftest">运行环境体检</el-button>
            <el-button size="small" @click="downloadSupportBundle">导出脱敏诊断 JSON</el-button>
          </div>
        </div>
        <div v-if="!selftest" style="font-size:13px; color:#64748b;">
          点击「运行环境体检」即可检查 Python、OpenSSL、中文路径 SQLite 写入与核心依赖；遇到安装问题可直接导出脱敏诊断包发给助教排查。
        </div>
        <el-table v-else :data="selftest.checks" size="small" border>
          <el-table-column prop="name" label="检查项" width="150" />
          <el-table-column label="状态" width="90">
            <template #default="{ row }">
              <el-tag :type="row.status === 'ok' ? 'success' : (row.status === 'fail' ? 'danger' : 'warning')" size="small">
                {{ row.status.toUpperCase() }}
              </el-tag>
            </template>
          </el-table-column>
          <el-table-column label="结果详情">
            <template #default="{ row }">{{ typeof row.detail === 'object' ? JSON.stringify(row.detail) : row.detail }}</template>
          </el-table-column>
          <el-table-column prop="advice" label="说明与建议" />
        </el-table>
      </div>
    </div>
  `,
};
