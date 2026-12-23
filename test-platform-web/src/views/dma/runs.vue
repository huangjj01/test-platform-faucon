<template>
  <div class="app-container">
    <div class="bar">
      <h2>执行记录</h2>
      <el-button icon="el-icon-refresh" @click="load">刷新</el-button>
      <el-button type="primary" @click="$router.push('/dma/cases')">用例管理</el-button>
    </div>
    <el-alert v-if="error" :title="error" type="error" />
    <el-card v-if="detail" class="report" shadow="never">
      <div slot="header">任务 #{{ detail.id }} <el-tag :type="color(detail.state)">{{ label(detail.state) }}</el-tag></div>
      <el-alert v-for="(e,i) in detail.results.filter(x => x.error)" :key="'err'+i" type="error" :title="e.error + ' ' + e.message" />
      <section v-for="(c,i) in detail.snapshot" :key="i">
        <h4>{{ c.name }} · v{{ c.version }}</h4>
        <el-table :data="rows(c,i)" size="small">
          <el-table-column prop="sequence" label="步骤" width="62" />
          <el-table-column prop="action" label="动作" width="88" />
          <el-table-column label="结果" width="96">
            <template slot-scope="{ row }"><el-tag :type="color(row.state)" size="mini">{{ label(row.state) }}</el-tag></template>
          </el-table-column>
          <el-table-column label="请求 / 预期与实际 FIX 字段" min-width="270">
            <template slot-scope="{ row }">
              <div v-if="row.error" class="bad">{{ row.error }}</div>
              <template v-if="row.sent">
                <small>{{ row.sent.request_id }}</small>
                <div>{{ pairs(row.sent.tags) }}</div>
              </template>
              <template v-if="row.expect">
                <div>预期 {{ pairs(row.expect) }}</div>
                <div v-if="row.received">实际 {{ pairs(row.received) }}</div>
              </template>
            </template>
          </el-table-column>
          <el-table-column prop="elapsed_ms" label="耗时 ms" width="95" />
        </el-table>
      </section>
    </el-card>
    <h3>最近 100 条任务</h3>
    <el-table :data="history">
      <el-table-column label="编号" prop="id" width="78" />
      <el-table-column label="提交时间（UTC）" width="190"><template slot-scope="{ row }">{{ row.created.replace('T',' ') }}</template></el-table-column>
      <el-table-column label="用例" min-width="180"><template slot-scope="{ row }">{{ row.names.join('、') }}</template></el-table-column>
      <el-table-column label="状态"><template slot-scope="{ row }"><el-tag :type="color(row.state)">{{ label(row.state) }}</el-tag></template></el-table-column>
      <el-table-column label="操作" width="100"><template slot-scope="{ row }"><el-button type="text" @click="open(row.id)">查看报告</el-button></template></el-table-column>
    </el-table>
  </div>
</template>
<script>
import request from '@/utils/request'
export default {
  name: 'DmaRuns',
  data() {
    return { history: [], detail: null, timer: null, error: '', generation: 0 }
  },
  watch: {
    '$route.query.id'() { this.detail = null; this.load() }
  },
  created() { this.load() },
  beforeDestroy() { this.generation++; clearTimeout(this.timer) },
  methods: {
    label(s) { return ({ QUEUED: '排队中', RUNNING: '执行中', ERROR: '异常', FAILED: '失败', PASSED: '通过', SENT: '已发送', WAIT: '未执行' })[s] || s },
    color(s) { return ({ PASSED: 'success', FAILED: 'danger', ERROR: 'danger', RUNNING: 'warning', WAIT: 'info' })[s] || '' },
    pairs(o) { return Object.entries(o).map(([k, v]) => k + '=' + v).join(' | ') },
    rows(c, i) {
      const r = this.detail.results[i]
      return c.data.map((step, j) => {
        const actual = r && r.steps && r.steps[j]
        const state = !actual ? 'WAIT' : actual.error ? 'FAILED' : actual.sent ? 'SENT' : 'PASSED'
        return { ...step, ...actual, state }
      })
    },
    open(id) {
      if (String(id) !== this.$route.query.id) this.$router.push('/dma/runs?id=' + id)
      window.scrollTo(0, 0)
    },
    async load() {
      clearTimeout(this.timer)
      const gen = ++this.generation
      const id = this.$route.query.id
      try {
        const [list, detail] = await Promise.all([request.get('/api/dma/runs'), id && request.get('/api/dma/runs/' + Number(id))])
        if (gen !== this.generation) return
        this.error = ''
        this.history = list.data
        this.detail = detail && detail.data
        if (this.history.concat(this.detail || []).some(r => ['RUNNING', 'QUEUED'].includes(r.state))) {
          this.timer = setTimeout(this.load, 1500)
        }
      } catch (e) { this.error = '读取任务失败，请刷新重试' }
    }
  }
}
</script>
<style scoped>
.bar { display: flex; align-items: center; margin-bottom: 16px; }
h2 { margin: 0 auto 0 0; }
.bad { color: #c23434; }
small { color: #67768a; }
.report { margin-bottom: 28px; }
</style>
