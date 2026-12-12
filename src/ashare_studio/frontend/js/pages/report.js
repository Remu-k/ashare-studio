// Page 5: 体检与报告 (Deflated Sharpe checker, PIT look-ahead diagnostic, HTML/CSV export)
import { apiGet, apiPost, fmtNum, fmtPct } from "../api.js";
import { renderDsrChart } from "../charts.js";

export default {
  name: "ReportPage",
  data() {
    return {
      dsrForm: { observed_sharpe: 1.8, n_trials: 100, n_days: 504 },
      dsrResult: null,
      pitResult: null,
      loadingPit: false,
      runs: [],
    };
  },
  mounted() {
    this.runDsr();
    this.loadRuns();
  },
  methods: {
    fmtNum,
    fmtPct,
    async runDsr() {
      try {
        this.dsrResult = await apiPost("/api/diagnostics/dsr", this.dsrForm);
        this.$nextTick(() => renderDsrChart(this.$refs.dsrChart, this.dsrResult));
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async runPit() {
      this.loadingPit = true;
      try {
        this.pitResult = await apiPost("/api/diagnostics/pit", {});
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.loadingPit = false;
      }
    },
    async loadRuns() {
      try {
        this.runs = await apiGet("/api/backtests");
      } catch (e) {
        // ignore if empty
      }
    },
    exportFile(runId, ext) {
      window.open(`/api/backtests/${encodeURIComponent(runId)}/export.${ext}`, "_blank");
    },
  },
  template: `
    <div>
      <div class="two-col">
        <div class="panel-card">
          <div class="panel-title">
            <span>Deflated Sharpe Ratio 过拟合体检器</span>
            <el-tag v-if="dsrResult" :type="dsrResult.dsr_prob >= 0.95 ? 'success' : 'danger'" size="small">
              有效概率 {{ (dsrResult.dsr_prob * 100).toFixed(1) }}%
            </el-tag>
          </div>
          <el-form label-width="115px" size="small">
            <el-form-item label="观测年化夏普">
              <el-input-number v-model="dsrForm.observed_sharpe" :min="-2" :max="6" :step="0.1" @change="runDsr" />
            </el-form-item>
            <el-form-item label="累计试错次数 N">
              <el-input-number v-model="dsrForm.n_trials" :min="1" :max="5000" :step="10" @change="runDsr" />
            </el-form-item>
            <el-form-item label="回测交易日数">
              <el-input-number v-model="dsrForm.n_days" :min="100" :max="3000" :step="60" @change="runDsr" />
            </el-form-item>
          </el-form>
          <div v-if="dsrResult" class="callout-warn" style="margin-bottom:10px;">
            {{ dsrResult.verdict }}（Bailey &amp; López de Prado 2014）
          </div>
          <div ref="dsrChart" class="chart-box-sm"></div>
        </div>

        <div class="panel-card">
          <div class="panel-title">
            <span>财报 PIT 公告日 vs 报告期前视偏差实测</span>
            <el-button type="primary" size="small" :loading="loadingPit" @click="runPit">一键运行 PIT 实测</el-button>
          </div>
          <div class="callout-info">
            在当前本地数据库上，用完全相同的 ROE + 净利增速 Top-10 策略分别按「报告期期末 end_date（错误前视）」与「公告日 ann_date（严格 PIT）」回测，直观揭示财报偷看水分。
          </div>
          <div v-if="!pitResult" style="color:#64748b; font-size:13px; padding:18px 0;">
            点击右上角「一键运行 PIT 实测」开始检验当前数据集。
          </div>
          <div v-else-if="!pitResult.available" class="callout-warn">{{ pitResult.message }}</div>
          <div v-else>
            <el-descriptions :column="2" border size="small">
              <el-descriptions-item label="平均财报披露滞后">{{ pitResult.avg_disclosure_lag_days }} 天</el-descriptions-item>
              <el-descriptions-item label="前视虚增年化差">
                <strong style="color:#dc2626;">{{ fmtPct(pitResult.lookahead_gap_annual) }}</strong>
              </el-descriptions-item>
              <el-descriptions-item label="报告期对齐（错误前视）年化">{{ fmtPct(pitResult.report_date_annual_return) }}</el-descriptions-item>
              <el-descriptions-item label="报告期对齐夏普">{{ fmtNum(pitResult.report_date_sharpe) }}</el-descriptions-item>
              <el-descriptions-item label="公告日 PIT（真实防前视）年化">{{ fmtPct(pitResult.pit_annual_return) }}</el-descriptions-item>
              <el-descriptions-item label="公告日 PIT 夏普">{{ fmtNum(pitResult.pit_sharpe) }}</el-descriptions-item>
            </el-descriptions>
          </div>
        </div>
      </div>

      <div class="panel-card">
        <div class="panel-title">
          <span>一键导出离线合规回测报告（HTML 可打印 PDF / UTF-8 CSV 净值表）</span>
          <el-button size="small" @click="loadRuns">刷新列表</el-button>
        </div>
        <el-table :data="runs" size="small" border>
          <el-table-column prop="run_id" label="Run ID" width="210" />
          <el-table-column prop="name" label="回测名称" />
          <el-table-column label="真实年化" width="110">
            <template #default="{ row }">{{ fmtPct(row.summary?.realistic?.annual_return) }}</template>
          </el-table-column>
          <el-table-column label="真实夏普" width="95">
            <template #default="{ row }">{{ fmtNum(row.summary?.realistic?.sharpe_ratio) }}</template>
          </el-table-column>
          <el-table-column label="水分差" width="105">
            <template #default="{ row }">{{ row.summary?.phantom_alpha_gap != null ? fmtPct(row.summary.phantom_alpha_gap) : '-' }}</template>
          </el-table-column>
          <el-table-column label="导出报告" width="200">
            <template #default="{ row }">
              <el-button size="small" type="primary" plain @click="exportFile(row.run_id, 'html')">HTML 报告</el-button>
              <el-button size="small" @click="exportFile(row.run_id, 'csv')">CSV 净值</el-button>
            </template>
          </el-table-column>
        </el-table>
      </div>
    </div>
  `,
};
