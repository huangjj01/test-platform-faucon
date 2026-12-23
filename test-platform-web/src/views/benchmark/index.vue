<template>
  <div class="app-container">
    <el-tabs v-model="benchType" @tab-click="handleTypeChange">
      <el-tab-pane label="wrk2" name="http" />
      <el-tab-pane label="Kafka" name="kafka" />
      <el-tab-pane label="Locust" name="locust" />
    </el-tabs>

    <div class="filter-bar">
      <el-select v-model="query.biz_name" clearable placeholder="业务线" style="width: 180px;" @change="handleSearch">
        <el-option v-for="item in bizList" :key="item.biz_name" :label="item.biz_name" :value="item.biz_name" />
      </el-select>
      <el-input v-model="query.name" clearable placeholder="按名称精确查询" style="width: 200px;" @keyup.enter.native="handleSearch" />
      <el-button type="primary" icon="el-icon-search" @click="handleSearch">查询</el-button>
      <el-button v-if="canOperate" type="primary" icon="el-icon-plus" @click="openEdit()">新建用例</el-button>
      <el-button v-if="canOperate" @click="openBiz">新增业务线</el-button>
      <el-button v-if="benchType === 'locust'" @click="openScripts">脚本管理</el-button>
    </div>

    <el-alert :closable="false" type="info" class="host-alert" :title="hostTitle" />

    <el-table v-loading="listLoading" :data="list" border fit>
      <el-table-column prop="name" label="名称" min-width="140" show-overflow-tooltip />
      <el-table-column prop="biz_name" label="业务线" width="120" />
      <el-table-column prop="instance" label="主机" width="140" show-overflow-tooltip />
      <el-table-column label="状态" width="100">
        <template slot-scope="{ row }">
          <el-tag :type="statusType(row.status)" size="mini">{{ row.status || '-' }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column v-if="benchType === 'http'" prop="urls" label="目标 URL" min-width="180" show-overflow-tooltip />
      <el-table-column v-if="benchType === 'kafka'" prop="topic" label="Topic" width="140" show-overflow-tooltip />
      <el-table-column v-if="benchType === 'locust'" prop="file" label="脚本" min-width="160" show-overflow-tooltip />
      <el-table-column prop="updated_time" label="更新时间" width="180" show-overflow-tooltip />
      <el-table-column v-if="canOperate" label="操作" width="280" fixed="right">
        <template slot-scope="{ row }">
          <el-button type="text" :disabled="isRunning(row)" @click="openEdit(row)">编辑</el-button>
          <el-button type="text" :disabled="isRunning(row)" @click="handleExec(row)">执行</el-button>
          <el-button type="text" :disabled="!isRunning(row)" @click="handleStop(row)">停止</el-button>
          <el-button type="text" :disabled="!isRunning(row)" @click="handleTerminate(row)">强停</el-button>
          <el-button type="text" @click="handleResult(row)">结果</el-button>
          <el-button type="text" style="color: #F56C6C;" :disabled="isRunning(row)" @click="handleDelete(row)">删除</el-button>
        </template>
      </el-table-column>
    </el-table>

    <el-pagination
      :current-page="query.page"
      :page-size="query.size"
      :page-sizes="[10, 20]"
      :total="total"
      layout="total, sizes, prev, pager, next"
      style="margin-top: 16px; text-align: right;"
      @size-change="handleSizeChange"
      @current-change="handlePageChange"
    />

    <el-dialog :title="editForm.id ? '编辑压测用例' : '新建压测用例'" :visible.sync="editVisible" width="680px">
      <el-form ref="editForm" :model="editForm" :rules="editRules" label-width="120px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="editForm.name" :disabled="!!editForm.id" />
        </el-form-item>
        <el-form-item label="业务线">
          <el-select v-model="editForm.biz_name" filterable allow-create placeholder="业务线" style="width: 100%;">
            <el-option v-for="item in bizList" :key="item.biz_name" :label="item.biz_name" :value="item.biz_name" />
          </el-select>
        </el-form-item>
        <el-form-item label="主机" prop="instance">
          <el-select v-model="editForm.instance" placeholder="从主机列表选择" style="width: 100%;">
            <el-option v-for="item in hosts" :key="item" :label="item" :value="item" />
          </el-select>
        </el-form-item>

        <template v-if="benchType === 'http'">
          <el-form-item label="目标 URL">
            <el-input v-model="editForm.urls" placeholder="http://target/api/order" />
          </el-form-item>
          <el-form-item label="请求方法">
            <el-select v-model="editForm.http_type">
              <el-option label="GET" value="GET" />
              <el-option label="POST" value="POST" />
              <el-option label="PUT" value="PUT" />
              <el-option label="DELETE" value="DELETE" />
            </el-select>
          </el-form-item>
          <el-form-item label="线程">
            <el-input v-model="editForm.threads" />
          </el-form-item>
          <el-form-item label="持续时间">
            <el-input v-model="editForm.duration" placeholder="30s / 1m / 1h" />
          </el-form-item>
          <el-form-item label="连接数">
            <el-input v-model="editForm.connections" />
          </el-form-item>
          <el-form-item label="QPS">
            <el-input v-model="editForm.qps" />
          </el-form-item>
          <el-form-item label="Headers">
            <el-input v-model="editForm.headers" type="textarea" :rows="2" />
          </el-form-item>
          <el-form-item v-if="['POST', 'PUT', 'PATCH', 'DELETE'].indexOf(editForm.http_type) !== -1" label="Body">
            <el-input v-model="editForm.msg" type="textarea" :rows="4" placeholder="Request body, for example JSON" />
          </el-form-item>
        </template>

        <template v-if="benchType === 'kafka'">
          <el-form-item label="Topic">
            <el-input v-model="editForm.topic" />
          </el-form-item>
          <el-form-item label="Key">
            <el-input v-model="editForm.key" />
          </el-form-item>
          <el-form-item label="消息体">
            <el-input v-model="editForm.msg" type="textarea" :rows="3" />
          </el-form-item>
          <el-form-item label="Headers">
            <el-input v-model="editForm.headers" type="textarea" :rows="2" />
          </el-form-item>
          <el-form-item label="条数">
            <el-input v-model="editForm.count" placeholder="0 表示持续" />
          </el-form-item>
          <el-form-item label="Delay">
            <el-input v-model="editForm.delay" />
          </el-form-item>
          <el-form-item label="thread_ops">
            <el-input v-model="editForm.thread_ops" />
          </el-form-item>
        </template>

        <template v-if="benchType === 'locust'">
          <el-form-item label="关联脚本">
            <el-input v-model="editForm.file" placeholder="可在保存后于脚本管理上传并绑定" />
          </el-form-item>
        </template>

        <el-divider content-position="left">Job Resources</el-divider>
        <el-form-item label="CPU Request">
          <el-input v-model="editForm.job_cpu_request" placeholder="100m" />
        </el-form-item>
        <el-form-item label="CPU Limit">
          <el-input v-model="editForm.job_cpu_limit" placeholder="1" />
        </el-form-item>
        <el-form-item label="Memory Request">
          <el-input v-model="editForm.job_memory_request" placeholder="128Mi" />
        </el-form-item>
        <el-form-item label="Memory Limit">
          <el-input v-model="editForm.job_memory_limit" placeholder="512Mi" />
        </el-form-item>
      </el-form>
      <div slot="footer">
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitEdit">保存</el-button>
      </div>
    </el-dialog>

    <el-dialog title="新增业务线" :visible.sync="bizVisible" width="400px">
      <el-input v-model="newBiz" placeholder="biz_name" />
      <div slot="footer">
        <el-button @click="bizVisible = false">取消</el-button>
        <el-button type="primary" @click="submitBiz">确定</el-button>
      </div>
    </el-dialog>

    <el-dialog title="压测结果" :visible.sync="resultVisible" width="820px">
      <el-alert
        v-if="resultObject && resultObject.status"
        :title="'Status: ' + resultObject.status"
        :type="resultObject.status === 'finished' ? 'success' : (resultObject.status === 'running' ? 'warning' : 'error')"
        :closable="false"
        class="result-status"
      />
      <el-row v-if="resultObject && resultObject.metrics" :gutter="12" class="result-metrics">
        <el-col :span="6"><div class="result-metric"><span>Requests</span><strong>{{ resultObject.metrics.requests || 0 }}</strong></div></el-col>
        <el-col :span="6"><div class="result-metric"><span>RPS</span><strong>{{ resultObject.metrics.rps || 0 }}</strong></div></el-col>
        <el-col :span="6"><div class="result-metric"><span>Avg Latency</span><strong>{{ latencyValue('avg_ms') }} ms</strong></div></el-col>
        <el-col :span="6"><div class="result-metric"><span>P95 Latency</span><strong>{{ latencyValue('p95_ms') }} ms</strong></div></el-col>
      </el-row>
      <el-row v-if="resultObject && resultObject.metrics" :gutter="12" class="result-metrics">
        <el-col :span="6"><div class="result-metric"><span>Errors</span><strong class="result-error">{{ errorCount() }}</strong></div></el-col>
        <el-col :span="6"><div class="result-metric"><span>Duration</span><strong>{{ durationValue() }} s</strong></div></el-col>
        <el-col :span="12"><div class="result-metric result-command"><span>Engine</span><strong>{{ resultObject.engine || '-' }}</strong></div></el-col>
      </el-row>
      <el-collapse class="result-details">
        <el-collapse-item title="Raw result" name="raw">
          <pre class="json-pre">{{ resultText }}</pre>
        </el-collapse-item>
      </el-collapse>
    </el-dialog>

    <el-dialog title="Locust 脚本" :visible.sync="scriptVisible" width="720px">
      <div class="filter-bar">
        <el-select v-model="scriptBiz" placeholder="业务线" style="width: 160px;" @change="fetchScripts">
          <el-option v-for="item in bizList" :key="item.biz_name" :label="item.biz_name" :value="item.biz_name" />
        </el-select>
        <el-input v-model="uploadName" clearable placeholder="绑定用例名称（可选）" style="width: 200px;" />
        <el-upload
          :http-request="handleUpload"
          :show-file-list="false"
          action="#"
        >
          <el-button type="primary" size="small">上传脚本</el-button>
        </el-upload>
      </div>
      <el-table :data="scripts" border>
        <el-table-column prop="biz_name" label="业务线" width="140" />
        <el-table-column prop="file" label="文件" min-width="220" show-overflow-tooltip />
        <el-table-column v-if="canOperate" label="操作" width="100">
          <template slot-scope="{ row }">
            <el-button type="text" style="color: #F56C6C;" @click="handleDelScript(row)">删除</el-button>
          </template>
        </el-table-column>
      </el-table>
    </el-dialog>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import {
  addBenchmarkTesing,
  addBiz,
  delBenchmarkBusinessCfg,
  delTesting,
  execTesting,
  getBenchmarkBusinessCfg,
  getBenchmarkHostList,
  getBenchmarkTestings,
  getBizList,
  getHostListGo,
  getLocustHost,
  getResult,
  sendStop,
  terminateTesting,
  uploadFile
} from '@/api/benchmark'
import { canOperate as checkCanOperate, parseMaybeJson } from '@/utils/permission'

function createEmptyForm() {
  return {
    id: null,
    name: '',
    biz_name: '',
    instance: '',
    threads: '4',
    duration: '30s',
    connections: '100',
    qps: '50',
    urls: '',
    http_type: 'GET',
    headers: '',
    topic: '',
    key: '',
    msg: '',
    count: '0',
    delay: '0',
    thread_ops: '1',
    file: '',
    job_cpu_request: '100m',
    job_cpu_limit: '1',
    job_memory_request: '128Mi',
    job_memory_limit: '512Mi'
  }
}

export default {
  name: 'Benchmark',
  data() {
    return {
      benchType: 'http',
      list: [],
      total: 0,
      listLoading: false,
      submitLoading: false,
      bizList: [],
      hosts: [],
      query: {
        biz_name: '',
        name: '',
        page: 1,
        size: 10
      },
      editVisible: false,
      editForm: createEmptyForm(),
      editRules: {
        name: [{ required: true, message: '请输入名称', trigger: 'blur' }]
      },
      bizVisible: false,
      newBiz: '',
      resultVisible: false,
      resultText: '',
      resultObject: null,
      scriptVisible: false,
      scriptBiz: '',
      scripts: [],
      uploadName: '',
      timer: null
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    hostTitle() {
      const list = Array.isArray(this.hosts) ? this.hosts : []
      const text = list.length ? list.join(', ') : '无可用压测主机'
      return '当前主机：' + text
    }
  },
  created() {
    this.initMeta()
    this.fetchList()
  },
  beforeDestroy() {
    this.clearTimer()
  },
  methods: {
    emptyForm() {
      return createEmptyForm()
    },
    isRunning(row) {
      return !!(row && row.status === 'running')
    },
    statusType(status) {
      if (status === 'running') return 'warning'
      if (status === 'finished') return 'success'
      if (status === 'failed') return 'danger'
      return 'info'
    },
    initMeta() {
      getBizList().then(res => {
        this.bizList = Array.isArray(res.list) ? res.list : []
      }).catch(() => {
        this.bizList = []
      })
      this.fetchHosts()
    },
    fetchHosts() {
      let api = getBenchmarkHostList
      if (this.benchType === 'kafka') {
        api = getHostListGo
      } else if (this.benchType === 'locust') {
        api = getLocustHost
      }
      api().then(res => {
        this.hosts = Array.isArray(res.list) ? res.list : []
      }).catch(() => {
        this.hosts = []
      })
    },
    fetchList() {
      this.listLoading = true
      const params = {
        selectedOption: this.benchType,
        page: this.query.page,
        size: this.query.size
      }
      if (this.query.biz_name) {
        params.biz_name = this.query.biz_name
      }
      if (this.query.name) {
        params.name = this.query.name
      }
      getBenchmarkTestings(params).then(res => {
        this.list = Array.isArray(res.data) ? res.data : []
        this.total = res.totalAccount || 0
        this.listLoading = false
        this.watchRunning()
      }).catch(() => {
        this.listLoading = false
      })
    },
    watchRunning() {
      const running = (this.list || []).some(item => item.status === 'running')
      if (running && !this.timer) {
        this.timer = setInterval(() => {
          this.fetchList()
        }, 3000)
      }
      if (!running) {
        this.clearTimer()
      }
    },
    clearTimer() {
      if (this.timer) {
        clearInterval(this.timer)
        this.timer = null
      }
    },
    handleTypeChange() {
      this.query.page = 1
      this.fetchHosts()
      this.fetchList()
    },
    handleSearch() {
      this.query.page = 1
      this.fetchList()
    },
    handleSizeChange(size) {
      this.query.size = size
      this.query.page = 1
      this.fetchList()
    },
    handlePageChange(page) {
      this.query.page = page
      this.fetchList()
    },
    openEdit(row) {
      if (row && this.isRunning(row)) {
        this.$message.warning('执行中，不能编辑')
        return
      }
      if (row) {
        this.editForm = Object.assign(this.emptyForm(), row, {
          headers: row.headers || '',
          msg: row.msg || '',
          file: row.file || ''
        })
      } else {
        this.editForm = this.emptyForm()
        this.editForm.biz_name = this.query.biz_name
        if (this.hosts.length === 1) {
          this.editForm.instance = this.hosts[0]
        }
      }
      this.editVisible = true
      this.$nextTick(() => {
        if (this.$refs.editForm) {
          this.$refs.editForm.clearValidate()
        }
      })
    },
    submitEdit() {
      this.$refs.editForm.validate(valid => {
        if (!valid) return
        const payload = {
          name: this.editForm.name,
          biz_name: this.editForm.biz_name,
          instance: this.editForm.instance,
          job_cpu_request: this.editForm.job_cpu_request,
          job_cpu_limit: this.editForm.job_cpu_limit,
          job_memory_request: this.editForm.job_memory_request,
          job_memory_limit: this.editForm.job_memory_limit
        }
        if (this.benchType === 'http') {
          Object.assign(payload, {
            threads: this.editForm.threads,
            duration: this.editForm.duration,
            connections: this.editForm.connections,
            qps: this.editForm.qps,
            urls: this.editForm.urls,
            http_type: this.editForm.http_type,
            headers: this.editForm.headers,
            msg: this.editForm.msg
          })
        } else if (this.benchType === 'kafka') {
          Object.assign(payload, {
            topic: this.editForm.topic,
            key: this.editForm.key,
            msg: this.editForm.msg,
            headers: this.editForm.headers,
            count: this.editForm.count,
            delay: this.editForm.delay,
            thread_ops: this.editForm.thread_ops
          })
        }
        this.submitLoading = true
        addBenchmarkTesing(this.benchType, payload).then(() => {
          this.$message.success('已保存')
          this.editVisible = false
          this.submitLoading = false
          this.fetchList()
        }).catch(() => {
          this.submitLoading = false
        })
      })
    },
    handleDelete(row) {
      if (this.isRunning(row)) {
        this.$message.warning('执行中，不能删除')
        return
      }
      this.$confirm(`确认删除 ${row.name}？`, '提示', { type: 'warning' }).then(() => {
        return delTesting(row.name)
      }).then(() => {
        this.$message.success('已删除')
        this.fetchList()
      }).catch(() => {})
    },
    handleExec(row) {
      if (this.isRunning(row)) {
        this.$message.warning('执行中，不能再次执行')
        return
      }
      execTesting(row.name).then(() => {
        this.$message.success('已提交执行')
        this.fetchList()
      })
    },
    handleStop(row) {
      if (!this.isRunning(row)) {
        this.$message.warning('当前未在执行')
        return
      }
      sendStop(row.name).then(() => {
        this.$message.success('已停止')
        this.fetchList()
      })
    },
    handleTerminate(row) {
      if (!this.isRunning(row)) {
        this.$message.warning('当前未在执行')
        return
      }
      this.$confirm(`强停将清空 instance，确认对 ${row.name} 执行？`, '提示', { type: 'warning' }).then(() => {
        return terminateTesting(row.name)
      }).then(() => {
        this.$message.success('已强停')
        this.fetchList()
      }).catch(() => {})
    },
    handleResult(row) {
      getResult(row.name).then(res => {
        const raw = res.result != null ? res.result : row.result
        this.resultObject = this.parseResultObject(raw)
        this.resultText = parseMaybeJson(raw)
        this.resultVisible = true
      })
    },
    parseResultObject(raw) {
      if (raw && typeof raw === 'object') return raw
      if (typeof raw === 'string') {
        try { return JSON.parse(raw) } catch (e) { return null }
      }
      return null
    },
    latencyValue(key) {
      const latency = this.resultObject && this.resultObject.metrics && this.resultObject.metrics.latency
      return latency && latency[key] != null ? latency[key] : 0
    },
    durationValue() {
      const metrics = this.resultObject && this.resultObject.metrics
      return metrics && metrics.duration_sec != null ? metrics.duration_sec : 0
    },
    errorCount() {
      const errors = this.resultObject && this.resultObject.metrics && this.resultObject.metrics.errors
      if (!errors) return 0
      return Object.keys(errors).reduce((total, key) => total + Number(errors[key] || 0), 0)
    },
    openBiz() {
      this.newBiz = ''
      this.bizVisible = true
    },
    submitBiz() {
      if (!this.newBiz) {
        this.$message.warning('请填写业务线')
        return
      }
      addBiz(this.newBiz).then(() => {
        this.$message.success('已添加')
        this.bizVisible = false
        this.initMeta()
      })
    },
    openScripts() {
      this.scriptBiz = this.query.biz_name || (this.bizList[0] && this.bizList[0].biz_name) || 'default'
      this.scriptVisible = true
      this.fetchScripts()
    },
    fetchScripts() {
      if (!this.scriptBiz) return
      getBenchmarkBusinessCfg({
        c: this.scriptBiz,
        page: 1,
        size: 20
      }).then(res => {
        this.scripts = res.data || []
      })
    },
    handleUpload(option) {
      const formData = new FormData()
      formData.append('file', option.file)
      formData.append('biz_name', this.scriptBiz || 'default')
      if (this.uploadName) {
        formData.append('name', this.uploadName)
      }
      uploadFile(formData).then(() => {
        this.$message.success('上传成功')
        option.onSuccess()
        this.fetchScripts()
        this.fetchList()
      }).catch(err => {
        option.onError(err)
      })
    },
    handleDelScript(row) {
      this.$confirm(`确认删除 ${row.file}？`, '提示', { type: 'warning' }).then(() => {
        return delBenchmarkBusinessCfg(row.file)
      }).then(() => {
        this.$message.success('已删除')
        this.fetchScripts()
      }).catch(() => {})
    }
  }
}
</script>

<style scoped>
.filter-bar {
  margin-bottom: 12px;
}
.filter-bar > * {
  margin-right: 8px;
  margin-bottom: 8px;
  display: inline-block;
  vertical-align: middle;
}
.host-alert {
  margin-bottom: 12px;
}
.json-pre {
  margin: 0;
  max-height: 360px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}
.result-status { margin-bottom: 12px; }
.result-metrics { margin-bottom: 12px; }
.result-metric { min-height: 64px; padding: 10px 12px; background: #f5f7fa; border-radius: 4px; }
.result-metric span { display: block; color: #909399; font-size: 12px; margin-bottom: 6px; }
.result-metric strong { color: #303133; font-size: 18px; }
.result-metric .result-error { color: #f56c6c; }
.result-command strong { font-size: 14px; }
.result-details { margin-top: 12px; }
</style>
