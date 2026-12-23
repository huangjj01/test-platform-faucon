<template>
  <main class="app-container parser">
    <header>
      <div>
        <h1>FIX 报文解析</h1>
        <p>粘贴报文或打开日志文件。内容在浏览器内解析。</p>
      </div>
      <el-tag size="small" effect="plain">OMS_FIX44.xml</el-tag>
    </header>
    <section class="panel">
      <el-input v-model="source" type="textarea" :rows="6" aria-label="FIX 报文" placeholder="粘贴 FIX 报文或 QuickFIX 收发日志，支持 SOH、|、^A" />
      <div class="toolbar">
        <el-button type="primary" :loading="busy" :disabled="!source.trim()" @click="parse">解析报文</el-button>
        <el-button icon="el-icon-folder-opened" @click="$refs.file.click()">打开日志</el-button>
        <input ref="file" type="file" hidden @change="openFile">
        <el-button type="text" @click="loadExample">载入示例</el-button>
        <el-button v-if="source" type="text" @click="clear">清空</el-button>
      </div>
      <el-alert v-if="error" :title="error" type="error" :closable="false" show-icon />
    </section>

    <template v-if="messages.length">
      <section class="panel">
        <div class="section-title">
          <h2>消息时间线</h2>
          <span>{{ filtered.length }} / {{ messages.length }} 条</span>
        </div>
        <div class="toolbar filters">
          <el-input v-model.trim="query" size="small" clearable prefix-icon="el-icon-search" placeholder="搜索订单号、Tag、标的或消息类型" />
          <el-button size="small" :type="chain ? 'primary' : 'default'" :disabled="!selected" @click="toggleChain">
            {{ chain ? '显示全部消息' : '查看关联订单' }}
          </el-button>
        </div>
        <el-table :data="pageRows" highlight-current-row size="small" row-key="id" @row-click="selected = $event">
          <el-table-column prop="id" label="#" width="54" />
          <el-table-column prop="timestamp" label="发送时间（UTC）" min-width="155" />
          <el-table-column prop="direction" label="方向" width="65" />
          <el-table-column label="消息类型" min-width="170">
            <template slot-scope="{ row }">{{ row.name }} <small>{{ row.tags[35] }}</small></template>
          </el-table-column>
          <el-table-column prop="tags.11" label="ClOrdID" min-width="120" />
          <el-table-column prop="tags.55" label="标的" width="82" />
          <el-table-column label="状态" min-width="100">
            <template slot-scope="{ row }">{{ describe('39', row.tags[39]) || row.tags[39] || '—' }}</template>
          </el-table-column>
        </el-table>
        <el-pagination v-if="filtered.length > 30" :current-page.sync="page" :page-size="30" :total="filtered.length" layout="prev, pager, next" />
      </section>

      <section v-if="selected" class="panel">
        <div class="section-title">
          <h2>报文 #{{ selected.id }} · {{ selected.name }}</h2>
          <el-button type="text" @click="copy">复制报文</el-button>
        </div>
        <el-alert v-if="selected.tags[8] && selected.tags[8] !== dictionary.version" type="warning" :closable="false" :title="'报文版本 ' + selected.tags[8] + '，当前字典 ' + dictionary.version" />
        <pre>{{ selected.raw }}</pre>
        <el-table :data="selected.fields" size="small">
          <el-table-column prop="tag" label="Tag" width="82" />
          <el-table-column label="字段 / 含义" min-width="290">
            <template slot-scope="{ row }">
              <div v-if="dictionary.fields[row.tag]">
                <strong>{{ dictionary.fields[row.tag].name }}</strong>
                <small class="field-type">{{ dictionary.fields[row.tag].type }}</small>
                <div class="field-help">{{ dictionary.fields[row.tag].description || '暂无字段说明' }}</div>
              </div>
              <div v-else>字典未定义</div>
            </template>
          </el-table-column>
          <el-table-column prop="value" label="实际值" min-width="145" />
          <el-table-column label="值含义" min-width="115">
            <template slot-scope="{ row }">{{ describe(row.tag, row.value) || '—' }}</template>
          </el-table-column>
          <el-table-column v-if="selected.fields.some(field => field.group)" prop="group" label="重复组" width="120" />
        </el-table>
      </section>
    </template>
  </main>
</template>

<script>
import { orderChain, parseFix, readDictionary, tagDescription } from '@/utils/fixParser'

const EXAMPLE = [
  '8=FIX.4.4|35=D|49=CLIENT|56=SERVER|52=20261217-06:00:00.000|11=DEMO-01|55=600000|54=1|38=100|40=2|44=10.00|15=0|207=1|',
  '8=FIX.4.4|35=8|49=SERVER|56=CLIENT|52=20261217-06:00:00.100|11=DEMO-01|37=ORDER-01|150=0|39=0|55=600000|',
  '8=FIX.4.4|35=F|49=CLIENT|56=SERVER|52=20261217-06:00:01.000|11=DEMO-02|41=DEMO-01|37=ORDER-01|55=600000|',
  '8=FIX.4.4|35=8|49=SERVER|56=CLIENT|52=20261217-06:00:01.100|11=DEMO-02|41=DEMO-01|37=ORDER-01|150=4|39=4|151=0|55=600000|'
].join('\n')
const MAX_BYTES = 10 * 1024 * 1024

export default {
  name: 'FixParser',
  data() {
    return { source: '', dictionary: null, messages: [], selected: null, chain: null, query: '', page: 1, busy: false, error: '' }
  },
  computed: {
    filtered() {
      const query = this.query.toLowerCase()
      return this.messages.filter(row =>
        (!this.chain || this.chain.has(row.id)) &&
        (!query || (row.raw + ' ' + row.name).toLowerCase().includes(query)))
    },
    pageRows() {
      return this.filtered.slice((this.page - 1) * 30, this.page * 30)
    }
  },
  watch: {
    query() { this.page = 1 }
  },
  methods: {
    describe(tag, value) {
      return tagDescription(this.dictionary, { tag, value })
    },
    clear() {
      Object.assign(this, { source: '', messages: [], selected: null, chain: null, query: '', page: 1, error: '' })
    },
    loadExample() {
      this.source = EXAMPLE
      return this.parse()
    },
    async openFile(event) {
      const file = event.target.files[0]
      event.target.value = ''
      if (!file) return
      if (file.size > MAX_BYTES) {
        this.error = '文件超过 10 MiB，请截取需要排查的日志。'
        return
      }
      try {
        this.source = await file.text()
        await this.parse()
      } catch (error) {
        this.error = error.message || '文件读取失败'
      }
    },
    async parse() {
      if (this.busy) return
      this.busy = true
      this.error = ''
      this.selected = null
      this.messages = []
      this.chain = null
      this.query = ''
      this.page = 1
      try {
        const source = this.source
        if (new Blob([source]).size > MAX_BYTES) throw new Error('报文超过 10 MiB，请截取需要排查的日志。')
        if (!this.dictionary) {
          const response = await fetch(process.env.BASE_URL + 'fix-dictionary/OMS_FIX44.xml')
          if (!response.ok) throw new Error('无法读取 OMS_FIX44.xml')
          this.dictionary = readDictionary(await response.text())
        }
        if (source !== this.source) return
        this.messages = Object.freeze(parseFix(source, this.dictionary))
        this.selected = this.messages[0] || null
        if (!this.selected) this.error = '未找到 FIX 字段，请检查报文格式。'
      } catch (error) {
        this.error = error.message || '解析失败'
      } finally {
        this.busy = false
      }
    },
    toggleChain() {
      this.chain = this.chain ? null : orderChain(this.messages, this.selected)
      this.page = 1
    },
    async copy() {
      try {
        await navigator.clipboard.writeText(this.selected.raw)
        this.$message.success('已复制报文')
      } catch (error) {
        this.$message.error('无法访问剪贴板，请手动选中报文复制。')
      }
    }
  }
}
</script>

<style scoped>
.parser { color: #243954; max-width: 1500px; margin: auto; }
header, .section-title { display: flex; align-items: center; justify-content: space-between; gap: 14px; }
h1 { font-size: 23px; margin: 0; }
h2 { font-size: 16px; margin: 0; }
header p, .section-title span, small { color: #607187; font-size: 13px; }
.panel { background: #fff; border: 1px solid #e1e7ef; border-radius: 6px; margin: 16px 0; padding: 16px; }
.toolbar { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; margin-top: 12px; }
.toolbar .el-button { margin-left: 0; }
.filters { margin-bottom: 8px; }
.filters .el-input { max-width: 360px; }
.field-type { margin-left: 6px; }
.field-help { color: #50647a; line-height: 1.5; margin-top: 3px; }
pre { padding: 12px; background: #f3f6fa; border-radius: 4px; white-space: pre-wrap; overflow-wrap: anywhere; }
.el-alert { margin-top: 10px; }
.el-pagination { margin-top: 10px; }
.parser ::v-deep .el-textarea__inner { font-family: Menlo, monospace; }
</style>
