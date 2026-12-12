// Reusable ECharts 5 wrappers with automatic resize management

const _instances = new WeakMap();

function getChart(el) {
  if (!el || !window.echarts) return null;
  let inst = _instances.get(el);
  if (!inst || inst.isDisposed()) {
    inst = window.echarts.init(el);
    _instances.set(el, inst);
    if (window.ResizeObserver) {
      const ro = new ResizeObserver(() => {
        if (!inst.isDisposed()) inst.resize();
      });
      ro.observe(el);
    }
  }
  return inst;
}

export function renderIcChart(el, report) {
  const chart = getChart(el);
  if (!chart || !report?.ic_series) return;
  const { dates = [], values = [], cum_values = [] } = report.ic_series;
  chart.setOption({
    tooltip: { trigger: "axis" },
    legend: { top: 0, data: ["逐期 RankIC", "累计 RankIC"] },
    grid: { left: 52, right: 54, top: 36, bottom: 32 },
    xAxis: { type: "category", data: dates },
    yAxis: [
      { type: "value", name: "RankIC", splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } } },
      { type: "value", name: "累计 IC", splitLine: { show: false } },
    ],
    series: [
      {
        name: "逐期 RankIC",
        type: "bar",
        data: values,
        itemStyle: { color: (p) => (p.value >= 0 ? "#2563eb" : "#94a3b8") },
      },
      {
        name: "累计 RankIC",
        type: "line",
        yAxisIndex: 1,
        smooth: false,
        showSymbol: false,
        lineStyle: { width: 2.4, color: "#ea580c" },
        data: cum_values,
      },
    ],
  }, true);
}

export function renderQuintileChart(el, report) {
  const chart = getChart(el);
  if (!chart || !report?.layered_group_mean_return) return;
  const entries = Object.entries(report.layered_group_mean_return).sort((a, b) => Number(a[0]) - Number(b[0]));
  const labels = entries.map(([k]) => `Q${Number(k) + 1}`);
  const vals = entries.map(([, v]) => Number((v * 100).toFixed(3)));
  chart.setOption({
    tooltip: { trigger: "axis", valueFormatter: (v) => `${v}%` },
    grid: { left: 54, right: 24, top: 30, bottom: 32 },
    xAxis: { type: "category", data: labels },
    yAxis: {
      type: "value",
      name: "单期平均收益 (%)",
      splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } },
    },
    series: [
      {
        type: "bar",
        barWidth: "48%",
        data: vals,
        itemStyle: {
          borderRadius: [4, 4, 0, 0],
          color: (p) => (p.value >= 0 ? "#2563eb" : "#dc2626"),
        },
        label: { show: true, position: "top", formatter: "{c}%" },
      },
    ],
  }, true);
}

export function renderBacktestNavChart(el, detail) {
  const chart = getChart(el);
  if (!chart || !detail?.series?.realistic) return;
  const realS = detail.series.realistic;
  const naiveS = detail.series.naive;
  const benchS = detail.series.benchmark;
  const dates = realS.dates || [];

  // Compute realistic underwater drawdown (%)
  let peak = -Infinity;
  const dd = (realS.values || []).map((v) => {
    if (v > peak) peak = v;
    return Number(((v / peak - 1) * 100).toFixed(2));
  });

  const series = [
    {
      name: "真实规则净值（次日开盘/T+1/涨跌停/双边成本）",
      type: "line",
      showSymbol: false,
      lineStyle: { width: 2.6, color: "#1d4ed8" },
      data: realS.values,
      xAxisIndex: 0,
      yAxisIndex: 0,
    },
  ];
  const legend = ["真实规则净值（次日开盘/T+1/涨跌停/双边成本）"];

  if (naiveS?.values?.length) {
    series.push({
      name: "理想回测净值（收盘成交/无约束/零成本）",
      type: "line",
      showSymbol: false,
      lineStyle: { width: 2.2, type: "dashed", color: "#dc2626" },
      data: naiveS.values,
      xAxisIndex: 0,
      yAxisIndex: 0,
    });
    legend.push("理想回测净值（收盘成交/无约束/零成本）");
  }
  if (benchS?.values?.length) {
    series.push({
      name: "市场基准",
      type: "line",
      showSymbol: false,
      lineStyle: { width: 1.5, color: "#64748b" },
      data: benchS.values,
      xAxisIndex: 0,
      yAxisIndex: 0,
    });
    legend.push("市场基准");
  }

  series.push({
    name: "真实规则动态回撤 (%)",
    type: "line",
    showSymbol: false,
    lineStyle: { width: 1.2, color: "#dc2626" },
    areaStyle: { color: "rgba(220,38,38,0.18)" },
    data: dd,
    xAxisIndex: 1,
    yAxisIndex: 1,
  });

  chart.setOption({
    tooltip: { trigger: "axis" },
    legend: { top: 0, data: legend },
    grid: [
      { left: 58, right: 24, top: 40, height: "46%" },
      { left: 58, right: 24, top: "68%", height: "22%" },
    ],
    xAxis: [
      { type: "category", data: dates, axisLabel: { show: false }, gridIndex: 0 },
      { type: "category", data: dates, gridIndex: 1 },
    ],
    yAxis: [
      { type: "value", name: "累计净值", nameGap: 10, scale: true, gridIndex: 0, splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } } },
      { type: "value", name: "回撤%", nameGap: 10, gridIndex: 1, splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } } },
    ],
    series,
  }, true);
}

export function renderRejectionChart(el, breakdown) {
  const chart = getChart(el);
  if (!chart) return;
  const labelMap = {
    limit_up_buy: "涨停拒买",
    limit_down_sell: "跌停拒卖",
    suspended: "停牌拒单",
    t1_frozen: "T+1 冻结拒卖",
    cash_or_lot: "资金/整手不足",
  };
  const entries = Object.entries(breakdown || {});
  const names = entries.length ? entries.map(([k]) => labelMap[k] || k) : ["无拒单"];
  const vals = entries.length ? entries.map(([, v]) => Number(v)) : [0];
  chart.setOption({
    tooltip: { trigger: "axis" },
    grid: { left: 108, right: 28, top: 18, bottom: 26 },
    xAxis: { type: "value", splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } } },
    yAxis: { type: "category", data: names },
    series: [
      {
        type: "bar",
        barWidth: "52%",
        data: vals,
        itemStyle: { color: "#ea580c", borderRadius: [0, 4, 4, 0] },
        label: { show: true, position: "right" },
      },
    ],
  }, true);
}

export function renderDsrChart(el, dsrData) {
  const chart = getChart(el);
  if (!chart || !dsrData?.curve) return;
  const xs = dsrData.curve.map((p) => String(p.n_trials));
  const ys = dsrData.curve.map((p) => Number((p.dsr_prob * 100).toFixed(2)));
  chart.setOption({
    tooltip: { trigger: "axis", valueFormatter: (v) => `${v}%` },
    grid: { left: 56, right: 24, top: 30, bottom: 48 },
    xAxis: { type: "category", name: "累计试错次数 N", nameLocation: "middle", nameGap: 26, data: xs },
    yAxis: {
      type: "value",
      name: "真实有效概率 (%)",
      min: 0,
      max: 105,
      splitLine: { lineStyle: { type: "dashed", color: "#e2e8f0" } },
    },
    series: [
      {
        name: "Deflated Sharpe 概率",
        type: "line",
        data: ys,
        symbolSize: 8,
        lineStyle: { width: 2.6, color: "#2563eb" },
        itemStyle: { color: "#2563eb" },
        markLine: {
          silent: true,
          symbol: "none",
          lineStyle: { color: "#16a34a", type: "dashed", width: 1.6 },
          data: [{ yAxis: 95, name: "95% 显著门槛" }],
        },
      },
    ],
  }, true);
}
