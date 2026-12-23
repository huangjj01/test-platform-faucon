<template>
  <div class="app-container dma">
    <header>
      <div><h2>DMA 用例管理</h2><small>个人用例 · FIX 4.4</small></div>
      <div>
        <el-button icon="el-icon-document-copy" @click="edit(demo, true)">使用六步示例</el-button>
        <el-button type="primary" icon="el-icon-plus" @click="edit()">新增用例</el-button>
      </div>
    </header>
    <el-alert v-if="error" type="error" :title="error" :closable="false" show-icon />
    <section class="help">
      <h3>用例写法</h3>
      <p>步骤按 sequence 升序执行。每次下单、改单或撤单后都要添加 assert。</p>
      <p>下单和改单里，这四个字段可以直接写名字：symbol 对应 Tag 55 证券代码，side 对应 Tag 54 买卖方向（1 买 / 2 卖），qty 对应 Tag 38 数量，price 对应 Tag 44 价格。</p>
      <p>其他 FIX 字段写在 tags 对象里，键用 Tag 号。例如 "1" 是账户，"15" 是币种，"207" 是交易所。FixIn 下单通常还要带 1、15、207、9102、9107、9111。需要新的 Tag 时，直接加进 tags 即可。</p>
      <p>assert 的 expect 一律用 Tag 号，例如 "35"、"150"、"39"。这些 Tag 由引擎生成，不要写进 tags：8、9、10、11、34、35、41、43、49、52、56、60、122。</p>
    </section>
    <div class="tools">
      <el-input v-model="query" clearable prefix-icon="el-icon-search" placeholder="搜索用例名称" />
      <el-button icon="el-icon-refresh" @click="load">刷新</el-button>
      <el-button type="primary" :loading="sending" :disabled="loading || !selectedCases.length || selectedCases.length > maxBatchSize" @click="run(selectedCases)">批量执行 ({{ selectedCases.length }})</el-button>
      <el-button v-if="selectedCases.length" :disabled="sending" @click="$refs.caseTable.clearSelection()">清空选择</el-button>
      <el-button @click="$router.push('/dma/runs')">执行记录</el-button>
      <span>共 {{ filtered.length }} 条</span>
    </div>
    <el-alert v-if="selectedCases.length > maxBatchSize" type="warning" :title="'每批最多执行 ' + maxBatchSize + ' 条用例'" :closable="false" show-icon />
    <el-table ref="caseTable" v-loading="loading" row-key="id" :data="filtered" :empty-text="error ? '用例加载失败' : query ? '没有匹配的用例' : '暂无用例，可使用六步示例开始'" @selection-change="selectedIds = $event.map(row => row.id)">
      <el-table-column type="selection" width="48" :reserve-selection="true" />
      <el-table-column type="expand">
        <template slot-scope="{ row }">
          <div v-for="step in row.data" :key="step.sequence" class="step">
            <b>{{ step.sequence }}</b>
            <el-tag :type="step.action === 'assert' ? 'success' : ''" size="small">{{ step.action }}</el-tag>
            <code>{{ params(step) }}</code>
          </div>
        </template>
      </el-table-column>
      <el-table-column label="用例名称" prop="name" min-width="230" />
      <el-table-column label="步骤" width="86">
        <template slot-scope="{ row }">{{ row.data.length }}</template>
      </el-table-column>
      <el-table-column label="版本" width="80">
        <template slot-scope="{ row }">v{{ row.version }}</template>
      </el-table-column>
      <el-table-column label="操作" width="260">
        <template slot-scope="{ row }">
          <el-button type="text" :disabled="sending" @click="run([row])">执行</el-button>
          <el-button type="text" @click="edit(row)">编辑</el-button>
          <el-button type="text" @click="edit(row, true)">复制</el-button>
          <el-button type="text" @click="download(row)">导出</el-button>
          <el-button type="text" class="danger" @click="remove(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>
    <p>切换搜索条件会保留已选用例。批量任务按用例列表顺序串行执行。</p>
    <el-dialog :visible.sync="visible" :title="id ? '编辑用例 · v' + version : '新增用例'" width="min(800px, 94vw)" top="5vh" :close-on-click-modal="false">
      <el-form label-position="top">
        <el-form-item label="用例名称">
          <el-input v-model.trim="name" maxlength="160" show-word-limit />
        </el-form-item>
        <el-form-item label="步骤数组（JSON）">
          <el-input v-model="source" type="textarea" :rows="15" spellcheck="false" />
          <small>按 sequence 升序执行。每次下单、改单或撤单后都要添加 assert。symbol、side、qty、price 分别对应 Tag 55、54、38、44。其他字段写在 tags 里，键用 Tag 号。assert 的 expect 也用 Tag 号。</small>
        </el-form-item>
      </el-form>
      <el-alert v-if="issue" :title="issue" :closable="false" type="error" />
      <div slot="footer">
        <el-button @click="format">格式化 JSON</el-button>
        <el-button @click="visible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="save">保存用例</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import request from '@/utils/request'
import { listCases, saveCase, deleteCase } from '@/api/dma'
import examples from './demo.json'

function message(e) {
  const r = e.response
  const data = r && r.data
  if (data && typeof data === 'object') {
    if (typeof data.message === 'string' && data.message) return data.message
    if (typeof data.msg === 'string' && data.msg) return data.msg
    if (typeof data.detail === 'string' && data.detail) return data.detail
    if (Array.isArray(data.detail)) return data.detail.map(d => d.msg).join('；')
  }
  if (!r) return e.message || '网络错误'
  if (r.status === 403) return '需要管理员或测试员权限'
  if (r.status === 409) return '版本已变化，请保留当前编辑内容，刷新列表后重新编辑'
  if (r.status === 503) return 'DMA 存储尚未启用'
  return e.message
}

export default {
  name: 'DmaCases',
  data() {
    return {
      selectedIds: [], maxBatchSize: 100, sending: false, rows: [], query: '', demo: examples[0], loading: false, saving: false,
      visible: false, error: '', issue: '', name: '', id: null, version: null, source: ''
    }
  },
  computed: {
    selectedCases() {
      const ids = new Set(this.selectedIds)
      return this.rows.filter(row => ids.has(row.id))
    },
    filtered() {
      return this.rows.filter(row => row.name.toLowerCase().includes(this.query.trim().toLowerCase()))
    }
  },
  created() { this.load() },
  methods: {
    async run(rows) {
      if (this.sending || this.loading || !rows.length || rows.length > this.maxBatchSize) return
      this.sending = true
      try {
        const res = await request.post('/api/dma/runs', { case_ids: rows.map(row => row.id) }, { silent: true })
        this.$router.push('/dma/runs?id=' + res.data.run_id)
      } catch (e) {
        this.$message.error(message(e))
      } finally { this.sending = false }
    },
    params(step) {
      return Object.keys(step).filter(k => !['action', 'sequence'].includes(k))
        .map(k => k + '=' + JSON.stringify(step[k])).join('  ')
    },
    async load() {
      this.loading = true
      this.error = ''
      try {
        this.rows = (await listCases()).data
      } catch (e) {
        this.error = message(e)
      } finally {
        this.loading = false
      }
    },
    edit(row = {}, copy = false) {
      this.id = copy ? null : row.id
      this.version = row.version
      this.name = (row.name || '') + (copy && row.id ? ' - 副本' : '')
      this.source = JSON.stringify(row.data || this.demo.data.slice(0, 2), null, 2)
      this.issue = ''
      this.visible = true
    },
    format() {
      try {
        const steps = JSON.parse(this.source)
        if (!Array.isArray(steps) || !steps.length) throw new Error('请填写非空步骤数组')
        this.source = JSON.stringify(steps, null, 2)
        this.issue = ''
        return steps
      } catch (e) {
        this.issue = e.message
      }
    },
    async save() {
      const data = this.format()
      if (!data) return
      if (!this.name) { this.issue = '请填写用例名称'; return }
      this.saving = true
      try {
        await saveCase(this.id, { name: this.name, data, version: this.version })
        this.visible = false
        this.query = ''
        this.$message.success('用例已保存')
        await this.load()
      } catch (e) {
        this.issue = message(e)
      } finally {
        this.saving = false
      }
    },
    async remove(row) {
      const yes = await this.$confirm('确认删除「' + row.name + '」？', '删除用例', { type: 'warning' }).catch(() => false)
      if (!yes) return
      await deleteCase(row.id)
      await this.load()
    },
    download({ name, data, id }) {
      const a = document.createElement('a')
      a.href = URL.createObjectURL(new Blob([JSON.stringify([{ name, data }], null, 2)], { type: 'application/json' }))
      a.download = 'dma-case-' + id + '.json'
      a.click()
      setTimeout(() => URL.revokeObjectURL(a.href), 1000)
    }
  }
}
</script>

<style scoped>
.dma { color: #243954; }
header, .tools { display: flex; gap: 12px; align-items: center; flex-wrap: wrap; margin-bottom: 20px; }
header { justify-content: space-between; }
h2 { margin: 0 0 6px; font-size: 22px; }
small, p, .tools span { color: #63758c; font-size: 13px; }
.help { margin: 0 0 4px; padding: 14px 16px; background: #f4f7fb; border: 1px solid #e4ebf3; border-radius: 4px; }
.help h3 { margin: 0 0 8px; font-size: 14px; font-weight: 600; }
.help p { margin: 0 0 6px; line-height: 1.6; }
.help p:last-child { margin-bottom: 0; }
.el-form-item small { display: block; margin-top: 8px; line-height: 1.6; }
.tools .el-input { width: 290px; }
.tools { margin-top: 20px; }
.step { display: grid; grid-template-columns: 36px 90px 1fr; padding: 9px 0; gap: 10px; align-items: start; }
code { overflow-wrap: anywhere; white-space: pre-wrap; }
.danger { color: #c83939; }
.dma ::v-deep .el-textarea__inner { font: 13px/1.6 Menlo, monospace; }
</style>
