// Page 2: 因子研究 (Memory-safe per-factor computation, triple-evidence HAC/FM, ECharts)
import { apiGet, apiPost, fmtNum, fmtPct } from "../api.js";
import { renderIcChart, renderQuintileChart } from "../charts.js";

export default {
  name: "FactorsPage",
  emits: ["refresh-summary"],
  data() {
    return {
      horizon: 20,
      factors: [],
      computing: false,
      selectedFactor: null,
      detail: null,
      loadingDetail: false,
    };
  },
  mounted() {
    this.loadFactors();
  },
  methods: {
    fmtNum,
    fmtPct,
    async loadFactors() {
      try {
        this.factors = await apiGet("/api/factors");
        const firstReady = this.factors.find((f) => f.computed);
        if (firstReady && !this.selectedFactor) {
          this.selectFactor(firstReady.name);
        }
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async computeAll() {
      this.computing = true;
      try {
        const res = await apiPost("/api/factors/compute", { horizon: this.horizon });
        this.factors = res.factors || [];
        ElementPlus.ElMessage.success(`已完成 ${res.computed_count} 个因子的预处理与三重检验！`);
        this.$emit("refresh-summary");
        const firstReady = this.factors.find((f) => f.computed);
        if (firstReady) await this.selectFactor(firstReady.name);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.computing = false;
      }
    },
    async selectFactor(name) {
      this.selectedFactor = name;
      this.loadingDetail = true;
      try {
        this.detail = await apiGet(`/api/factors/${encodeURIComponent(name)}`);
        this.$nextTick(() => {
          renderIcChart(this.$refs.icChart, this.detail.report);
          renderQuintileChart(this.$refs.quintileChart, this.detail.report);
        });
      } catch (e) {
        ElementPlus.ElMessage.warning(e.message);
        this.detail = null;
      } finally {
        this.loadingDetail = false;
      }
    },
  },
  template: `
    <div>
      <div class="panel-card">
        <div class="panel-title">
          <span>单因子三重统计检验（MAD → Z-Score → 市值行业中性化 → Newey-West HAC）</span>
          <div style="display:flex; gap:10px; align-items:center;">
            <span style="font-size:13px; color:#475569;">前向窗口:</span>
            <el-select v-model="horizon" size="small" style="width:110px;">
              <el-option :value="5" label="5 交易日" />
              <el-option :value="10" label="10 交易日" />
              <el-option :value="20" label="20 交易日" />
            </el-select>
            <el-button type="primary" size="small" :loading="computing" @click="computeAll">
              一键计算并检验全部因子
            </el-button>
          </div>
        </div>
        <div class="callout-info">
          为什么必须看 <strong>HAC ICIR</strong> 而不是传统 ICIR？多日前向收益存在严重重叠自相关，传统 t 值会系统性虚高 1.5–2 倍；点击下方任意已算因子行即可查看累计 RankIC 与五分组单调性。
        </div>
        <el-table :data="factors" size="small" border highlight-current-row @row-click="(r) => r.computed && selectFactor(r.name)" style="cursor:pointer; width:100%;">
          <el-table-column prop="name" label="因子代码" min-width="115" />
          <el-table-column prop="label" label="中文名称" min-width="135" />
          <el-table-column prop="category" label="类别" width="84" />
          <el-table-column label="RankIC" width="82">
            <template #default="{ row }">{{ row.computed ? fmtNum(row.rankic_mean, 4) : '-' }}</template>
          </el-table-column>
          <el-table-column label="传统 ICIR" width="84">
            <template #default="{ row }">{{ row.computed ? fmtNum(row.icir_trad, 3) : '-' }}</template>
          </el-table-column>
          <el-table-column label="HAC ICIR" width="84">
            <template #default="{ row }">
              <strong>{{ row.computed ? fmtNum(row.icir_hac, 3) : '-' }}</strong>
            </template>
          </el-table-column>
          <el-table-column label="HAC t" width="74">
            <template #default="{ row }">{{ row.computed ? fmtNum(row.tstat_hac, 2) : '-' }}</template>
          </el-table-column>
          <el-table-column label="FM t 值" width="76">
            <template #default="{ row }">{{ row.computed ? fmtNum(row.fm_tstat, 2) : '-' }}</template>
          </el-table-column>
          <el-table-column label="多空均值" width="86">
            <template #default="{ row }">{{ row.computed ? fmtPct(row.long_short, 2) : '-' }}</template>
          </el-table-column>
          <el-table-column label="状态" width="76">
            <template #default="{ row }">
              <el-tag :type="row.computed ? 'success' : 'info'" size="small">{{ row.computed ? '已检验' : '未计算' }}</el-tag>
            </template>
          </el-table-column>
        </el-table>
      </div>

      <div v-if="detail" class="two-col">
        <div class="panel-card">
          <div class="panel-title">
            <span>{{ detail.label }} ({{ detail.name }}) · RankIC 时序与累计曲线</span>
            <el-tag size="small">有效样本 {{ detail.n_periods }} 期</el-tag>
          </div>
          <div ref="icChart" class="chart-box-sm"></div>
        </div>
        <div class="panel-card">
          <div class="panel-title">
            <span>五分组单调性检验（Q1 最低分 → Q5 最高分）</span>
            <el-tag type="warning" size="small">多空 {{ fmtPct(detail.long_short, 2) }}</el-tag>
          </div>
          <div ref="quintileChart" class="chart-box-sm"></div>
        </div>
      </div>
    </div>
  `,
};
