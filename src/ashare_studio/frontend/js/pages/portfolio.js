// Page 3: 多因子组合 (Strict horizon+1 IC/Max-ICIR combiner + Top-N builder + live preview)
import { apiGet, apiPost, fmtPct } from "../api.js";

export default {
  name: "PortfolioPage",
  props: ["sharedConfig"],
  emits: ["apply-and-backtest"],
  data() {
    return {
      availableFactors: [],
      form: {
        factor_names: ["rev_5d", "low_vol_20d", "roe_pit"],
        method: "equal",
        top_n: 10,
        freq: "M",
        weighting: "equal",
        max_weight: 0.15,
        size_exclude_quantile: 0.20,
        exclude_st: true,
        ic_window: 12,
        horizon: 20,
      },
      preview: null,
      loading: false,
    };
  },
  mounted() {
    if (this.sharedConfig) {
      Object.assign(this.form, this.sharedConfig);
    }
    this.loadFactors();
  },
  methods: {
    fmtPct,
    async loadFactors() {
      try {
        const list = await apiGet("/api/factors");
        this.availableFactors = list.filter((f) => f.computed);
        if (this.availableFactors.length) {
          const valid = new Set(this.availableFactors.map((f) => f.name));
          const kept = this.form.factor_names.filter((n) => valid.has(n));
          this.form.factor_names = kept.length ? kept : this.availableFactors.slice(0, 3).map((f) => f.name);
        }
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      }
    },
    async runPreview() {
      this.loading = true;
      try {
        this.preview = await apiPost("/api/portfolio/preview", this.form);
      } catch (e) {
        ElementPlus.ElMessage.error(e.message);
      } finally {
        this.loading = false;
      }
    },
    goBacktest() {
      this.$emit("apply-and-backtest", { ...this.form });
    },
  },
  template: `
    <div class="two-col">
      <div class="panel-card">
        <div class="panel-title">
          <span>多因子合成与 Top-N 组合配置</span>
          <el-tag type="info" size="small">严格 shift(horizon + 1) 防前视</el-tag>
        </div>
        <div class="callout-info">
          动态 IC / Max-ICIR 加权严格滞后 <code>horizon + 1</code> 个交易日，确保第 t 期的因子权重绝不偷看尚未实现的前向收益；个股缺测因子自动按有效因子 |w| 重新归一。
        </div>
        <el-form label-width="130px" size="default">
          <el-form-item label="入选因子">
            <el-checkbox-group v-model="form.factor_names">
              <el-checkbox v-for="f in availableFactors" :key="f.name" :value="f.name">
                {{ f.label }} ({{ f.name }})
              </el-checkbox>
            </el-checkbox-group>
            <div v-if="!availableFactors.length" style="color:#dc2626; font-size:12px;">
              暂无已计算因子，请先在「① 向导与数据」或「② 因子研究」完成计算。
            </div>
          </el-form-item>
          <el-form-item label="因子合成方法">
            <el-radio-group v-model="form.method">
              <el-radio value="equal">等权合成（最稳健基准）</el-radio>
              <el-radio value="ic">历史 RankIC 加权</el-radio>
              <el-radio value="max_icir">Max-ICIR 优化</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="调仓频率">
            <el-radio-group v-model="form.freq">
              <el-radio value="M">月频 (M)</el-radio>
              <el-radio value="W">周频 (W)</el-radio>
              <el-radio value="Q">季频 (Q)</el-radio>
            </el-radio-group>
          </el-form-item>
          <el-form-item label="持股数量 Top-N">
            <el-input-number v-model="form.top_n" :min="3" :max="50" />
          </el-form-item>
          <el-form-item label="单票权重上限">
            <el-slider v-model="form.max_weight" :min="0.05" :max="0.35" :step="0.01" show-input style="width:92%;" />
          </el-form-item>
          <el-form-item label="剔除小市值壳股">
            <el-slider v-model="form.size_exclude_quantile" :min="0" :max="0.40" :step="0.05" show-input style="width:92%;" />
          </el-form-item>
          <el-form-item label="剔除 ST 股票">
            <el-switch v-model="form.exclude_st" active-text="调仓日自动剔除 ST 股票" />
          </el-form-item>
        </el-form>
        <div style="display:flex; gap:10px;">
          <el-button type="primary" :loading="loading" :disabled="!form.factor_names.length" @click="runPreview">
            预览最新一期目标持仓
          </el-button>
          <el-button type="success" :disabled="!form.factor_names.length" @click="goBacktest">
            用此组合直接执行诚实回测 →
          </el-button>
        </div>
      </div>

      <div class="panel-card">
        <div class="panel-title">
          <span>目标持仓与最新因子权重预览</span>
          <el-tag v-if="preview" type="success" size="small">共 {{ preview.rebalance_count }} 期调仓 · 最新 {{ preview.latest_date }}</el-tag>
        </div>
        <div v-if="!preview" style="color:#64748b; font-size:13px; padding:24px 0; text-align:center;">
          配置左侧参数后点击「预览最新一期目标持仓」，核对入选股票与权重截断是否符合预期（仅展示教学模拟权重，不构成任何选股建议）。
        </div>
        <div v-else>
          <div style="margin-bottom:12px; display:flex; gap:8px; flex-wrap:wrap;">
            <el-tag v-for="(w, k) in preview.factor_weights" :key="k" effect="plain">
              {{ k }}: {{ (w * 100).toFixed(1) }}%
            </el-tag>
          </div>
          <el-table :data="preview.holdings" size="small" border max-height="420">
            <el-table-column prop="code" label="代码" width="115" />
            <el-table-column prop="name" label="名称" width="120" />
            <el-table-column prop="industry" label="行业" width="100" />
            <el-table-column label="目标权重">
              <template #default="{ row }">{{ fmtPct(row.weight, 2) }}</template>
            </el-table-column>
          </el-table>
        </div>
      </div>
    </div>
  `,
};
