<template>
  <div class="dashboard-page">
    <div class="dashboard-toolbar">
      <span class="toolbar-label">统计范围</span>
      <el-radio-group v-model="range" size="small" @change="loadData">
        <el-radio-button label="24h">24h</el-radio-button>
        <el-radio-button label="7d">7d</el-radio-button>
        <el-radio-button label="30d">30d</el-radio-button>
      </el-radio-group>
      <el-button size="small" icon="el-icon-refresh" :loading="loading" @click="loadData">刷新</el-button>
    </div>

    <el-alert v-if="error" type="error" :closable="false" :title="error" class="dashboard-error" />

    <el-row :gutter="16" class="metric-row">
      <el-col :xs="12" :sm="6">
        <el-card shadow="hover"><div class="metric-label">总执行次数</div><div class="metric-value">{{ overview.total_runs }}</div></el-card>
      </el-col>
      <el-col :xs="12" :sm="6">
        <el-card shadow="hover"><div class="metric-label">成功率</div><div class="metric-value success">{{ overview.success_rate }}%</div></el-card>
      </el-col>
      <el-col :xs="12" :sm="6">
        <el-card shadow="hover"><div class="metric-label">运行中</div><div class="metric-value warning">{{ overview.running }}</div></el-card>
      </el-col>
      <el-col :xs="12" :sm="6">
        <el-card shadow="hover"><div class="metric-label">失败数</div><div class="metric-value danger">{{ overview.failed }}</div></el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16">
      <el-col :xs="24" :lg="14">
        <el-card shadow="never" class="panel-card">
          <div slot="header" class="panel-header"><span>执行趋势</span><span class="panel-subtitle">{{ windowText }}</span></div>
          <div v-if="trend.length" class="trend-list">
            <div v-for="item in trend" :key="item.bucket" class="trend-item">
              <span class="trend-label">{{ formatBucket(item.bucket) }}</span>
              <div class="trend-bars">
                <div class="trend-bar automation" :style="{ width: barWidth(item.automation) }" title="接口自动化" />
                <div class="trend-bar performance" :style="{ width: barWidth(item.performance) }" title="性能测试" />
                <div class="trend-bar dma" :style="{ width: barWidth(item.dma) }" title="DMA 自动化" />
                <div class="trend-bar mock" :style="{ width: barWidth(item.mock_calls) }" title="Mock 调用" />
              </div>
              <span class="trend-number">{{ item.automation + item.performance + item.dma + item.mock_calls }}</span>
            </div>
          </div>
          <el-empty v-else description="暂无执行数据" :image-size="60" />
          <div class="legend"><span class="automation-dot" />接口自动化 <span class="performance-dot" />性能测试 <span class="dma-dot" />DMA 自动化 <span class="mock-dot" />Mock 调用</div>
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="10">
        <el-card shadow="never" class="panel-card">
          <div slot="header">测试类型概览</div>
          <div class="summary-block">
            <div class="summary-title">接口自动化</div>
            <div class="summary-grid"><span>执行 {{ automation.total }}</span><span class="success">通过 {{ automation.passed }}</span><span class="danger">失败 {{ automation.failed }}</span></div>
          </div>
          <div class="summary-block">
            <div class="summary-title">性能测试</div>
            <div class="summary-grid"><span>执行 {{ performance.total }}</span><span>RPS {{ performance.avg_rps }}</span><span>延迟 {{ performance.avg_latency_ms }} ms</span></div>
            <div class="summary-grid"><span>请求 {{ performance.requests }}</span><span class="danger">错误 {{ performance.errors }}</span></div>
          </div>
          <div class="summary-block">
            <div class="summary-title">DMA 自动化</div>
            <div class="summary-grid"><span>执行 {{ dma.total }}</span><span class="success">通过 {{ dma.passed }}</span><span class="danger">失败 {{ dma.failed }}</span></div>
          </div>
          <div class="summary-block">
            <div class="summary-title">Mock 平台</div>
            <div class="summary-grid"><span>接口 {{ mock.configured }}</span><span>调用 {{ mock.calls }}</span><span class="danger">错误 {{ mock.errors }}</span></div>
          </div>
        </el-card>
      </el-col>
    </el-row>

    <el-row :gutter="16" class="bottom-row">
      <el-col :xs="24" :lg="14">
        <el-card shadow="never" class="panel-card">
          <div slot="header">最近执行</div>
          <el-table v-if="recentRuns.length" :data="recentRuns" size="small" stripe>
            <el-table-column prop="type" label="类型" width="110">
              <template slot-scope="{ row }">{{ row.type === 'automation' ? '接口自动化' : (row.type === 'dma' ? 'DMA 自动化' : '性能测试') }}</template>
            </el-table-column>
            <el-table-column prop="name" label="用例" min-width="180" show-overflow-tooltip />
            <el-table-column prop="status" label="状态" width="90">
              <template slot-scope="{ row }"><el-tag size="mini" :type="statusType(row.status)">{{ row.status }}</el-tag></template>
            </el-table-column>
            <el-table-column prop="started_at" label="开始时间" width="180" show-overflow-tooltip />
          </el-table>
          <el-empty v-else description="暂无执行记录" :image-size="60" />
        </el-card>
      </el-col>
      <el-col :xs="24" :lg="10">
        <el-card shadow="never" class="panel-card">
          <div slot="header">Mock 调用排行</div>
          <el-table v-if="mock.top_paths.length" :data="mock.top_paths" size="small">
            <el-table-column prop="path" label="Path" show-overflow-tooltip />
            <el-table-column prop="calls" label="调用次数" width="90" />
            <el-table-column prop="errors" label="错误数" width="75" />
          </el-table>
          <el-empty v-else description="暂无 Mock 调用" :image-size="60" />
        </el-card>
      </el-col>
    </el-row>
  </div>
</template>

<script>
import { getDashboardOverview } from '@/api/dashboard'

const emptyData = () => ({
  overview: { total_runs: 0, success_rate: 0, running: 0, failed: 0 },
  automation: { total: 0, passed: 0, failed: 0, running: 0 },
  performance: { total: 0, requests: 0, avg_rps: 0, avg_latency_ms: 0, errors: 0 },
  dma: { total: 0, passed: 0, failed: 0, running: 0 },
  mock: { configured: 0, calls: 0, errors: 0, top_paths: [] },
  trend: [],
  recent_runs: [],
  window: {}
})

export default {
  name: 'Dashboard',
  data() {
    return { range: '7d', loading: false, error: '', data: emptyData() }
  },
  computed: {
    overview() { return this.data.overview },
    automation() { return this.data.automation },
    performance() { return this.data.performance },
    dma() { return this.data.dma },
    mock() { return this.data.mock },
    trend() { return this.data.trend },
    recentRuns() { return this.data.recent_runs },
    windowText() { return this.data.window.timezone || 'Asia/Shanghai' },
    trendMax() { return Math.max(1, ...(this.trend || []).map(item => Math.max(item.automation, item.performance, item.dma, item.mock_calls))) }
  },
  created() { this.loadData() },
  methods: {
    loadData() {
      this.loading = true
      this.error = ''
      getDashboardOverview({ range: this.range }).then(res => {
        this.data = Object.assign(emptyData(), res.data || {})
      }).catch(() => {
        this.error = '仪表台数据加载失败，请稍后重试'
      }).finally(() => {
        this.loading = false
      })
    },
    barWidth(value) { return `${Math.max(value ? 2 : 0, (value / this.trendMax) * 100)}%` },
    formatBucket(value) { return value ? value.replace('T', ' ').slice(0, 16) : '-' },
    statusType(status) {
      if (String(status).toLowerCase() === 'finished' || String(status).toLowerCase() === 'passed' || status === 'PASS') return 'success'
      if (String(status).toLowerCase() === 'running') return 'warning'
      return 'danger'
    }
  }
}
</script>

<style scoped>
.dashboard-page { padding: 16px; background: #f5f7fa; min-height: calc(100vh - 84px); }
.dashboard-toolbar { display: flex; align-items: center; gap: 12px; margin-bottom: 16px; }
.toolbar-label, .metric-label, .panel-subtitle { color: #909399; font-size: 13px; }
.dashboard-error { margin-bottom: 16px; }
.metric-row { margin-bottom: 16px; }
.metric-label { margin-bottom: 8px; }
.metric-value { font-size: 28px; font-weight: 600; color: #303133; }
.success { color: #67c23a; }.warning { color: #e6a23c; }.danger { color: #f56c6c; }
.panel-card { margin-bottom: 16px; }
.panel-header { display: flex; justify-content: space-between; align-items: center; }
.trend-item { display: flex; align-items: center; gap: 8px; margin: 11px 0; }
.trend-label { width: 120px; color: #606266; font-size: 12px; }
.trend-bars { flex: 1; display: flex; flex-direction: column; gap: 3px; }
.trend-bar { height: 5px; border-radius: 4px; min-width: 0; }.trend-bar.automation { background: #409eff; }.trend-bar.performance { background: #67c23a; }.trend-bar.dma { background: #9c27b0; }.trend-bar.mock { background: #e6a23c; }
.trend-number { width: 45px; text-align: right; color: #909399; font-size: 12px; }
.legend { color: #909399; font-size: 12px; margin-top: 14px; }.legend span { display: inline-block; width: 8px; height: 8px; border-radius: 50%; margin: 0 4px 0 10px; }.legend span:first-child { margin-left: 0; }.automation-dot { background: #409eff; }.performance-dot { background: #67c23a; }.dma-dot { background: #9c27b0; }.mock-dot { background: #e6a23c; }
.summary-block { padding: 12px 0; border-bottom: 1px solid #ebeef5; }.summary-block:last-child { border-bottom: 0; }.summary-title { font-weight: 600; margin-bottom: 8px; }.summary-grid { display: flex; gap: 18px; color: #606266; font-size: 13px; line-height: 24px; }
.bottom-row { margin-top: 0; }
</style>
