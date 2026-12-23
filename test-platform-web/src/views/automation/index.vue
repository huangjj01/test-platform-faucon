<template>
  <div class="app-container">
    <div class="filter-bar">
      <el-input v-model="query.group" clearable placeholder="按 group 精确筛选" style="width: 220px;" @keyup.enter.native="handleSearch" />
      <el-button type="primary" icon="el-icon-search" @click="handleSearch">查询</el-button>
      <el-button v-if="canOperate" type="primary" icon="el-icon-plus" @click="openEdit()">新建用例</el-button>
      <el-button @click="openReview">评审用例</el-button>
      <el-button v-if="canOperate && !generationDisabled" @click="openDraft">从需求生成</el-button>
      <el-button v-if="canOperate" type="success" @click="openGroupRun(false)">按组立即执行</el-button>
      <el-button v-if="canOperate" type="warning" @click="openGroupRun(true)">定时任务</el-button>
      <el-button v-if="canOperate" @click="openStop">停止定时</el-button>
    </div>

    <el-table v-loading="listLoading" :data="list" border fit>
      <el-table-column label="名称" min-width="180" show-overflow-tooltip>
        <template slot-scope="{ row }">
          <span>{{ row.name }}</span>
          <el-tag v-if="isChainCase(row)" size="mini" type="warning" class="name-flag">{{ chainCount(row) }} 个接口</el-tag>
          <el-tag v-if="row.stop_on_fail" size="mini" type="info" class="name-flag">失败即停</el-tag>
        </template>
      </el-table-column>
      <el-table-column prop="group" label="分组" width="110" show-overflow-tooltip />
      <el-table-column prop="method" label="方法" width="80" />
      <el-table-column label="URL" min-width="200" show-overflow-tooltip>
        <template slot-scope="{ row }">{{ row.host }}{{ row.uri }}</template>
      </el-table-column>
      <el-table-column label="断言" min-width="180" show-overflow-tooltip>
        <template slot-scope="{ row }">{{ assertionSummary(row) }}</template>
      </el-table-column>
      <el-table-column label="状态 / 最近结果" min-width="220">
        <template slot-scope="{ row }">
          <el-tag :type="statusType(row.status)" size="mini">{{ row.status || '-' }}</el-tag>
          <el-button v-if="hasResult(row)" type="text" @click="openResult(row)">{{ lastResultText(row) }}</el-button>
          <span v-else class="muted">{{ lastResultText(row) }}</span>
        </template>
      </el-table-column>
      <el-table-column prop="updated_time" label="更新时间" width="170" show-overflow-tooltip />
      <el-table-column v-if="canOperate" label="操作" width="200" fixed="right">
        <template slot-scope="{ row }">
          <el-button type="text" :disabled="isRunning(row)" @click="openEdit(row)">编辑</el-button>
          <el-button type="text" :disabled="isRunning(row)" @click="openDebug(row)">调试</el-button>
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

    <el-dialog
      class="edit-case-dialog"
      :title="editForm.id ? '编辑用例' : '新建用例'"
      :visible.sync="editVisible"
      width="920px"
      top="4vh"
    >
      <el-form ref="editForm" :model="editForm" :rules="editRules" label-width="110px">
        <el-form-item label="名称" prop="name">
          <el-input v-model="editForm.name" :disabled="!!editForm.id" placeholder="唯一名称" />
          <p v-if="editForm.renamedFrom" class="hint block-hint">已改名，避免覆盖（原名 {{ editForm.renamedFrom }}）</p>
        </el-form-item>
        <el-form-item label="分组" prop="group">
          <el-input v-model="editForm.group" placeholder="批量执行按 group" />
        </el-form-item>

        <div v-if="isChainEdit" class="step-tabs">
          <button
            v-for="(step, index) in editForm.steps"
            :key="index"
            type="button"
            :class="['step-tab', { active: editForm.activeStep === index }]"
            @click="editForm.activeStep = index"
          >
            {{ index + 1 }} {{ stepDisplayName(step, index) }}
          </button>
          <el-button type="text" icon="el-icon-plus" @click="addStep">添加接口</el-button>
        </div>

        <div v-if="currentStep">
          <div v-if="isChainEdit" class="step-head">
            <div class="section-title">接口 {{ editForm.activeStep + 1 }} · {{ stepDisplayName(currentStep, editForm.activeStep) }}</div>
            <span class="assert-ops">
              <el-button type="text" :disabled="editForm.activeStep === 0" @click="moveStep(-1)">上移</el-button>
              <el-button type="text" :disabled="editForm.activeStep === editForm.steps.length - 1" @click="moveStep(1)">下移</el-button>
              <el-button type="text" style="color: #F56C6C;" @click="removeStep(editForm.activeStep)">删除</el-button>
            </span>
          </div>

          <div class="section-title">{{ isChainEdit ? '请求' : '1. 请求' }}</div>
          <el-form-item v-if="isChainEdit" label="步骤名">
            <el-input v-model="currentStep.name" placeholder="如 登录、下单" />
          </el-form-item>
          <el-form-item label="Host">
            <el-input v-model="currentStep.host" placeholder="http://127.0.0.1:8000 不要末尾 /" />
          </el-form-item>
          <el-form-item label="URI">
            <el-input v-model="currentStep.uri" placeholder="/health" />
            <p v-if="isChainEdit && editForm.activeStep > 0" class="hint block-hint">可用前面抽出的变量，例如 ${token}</p>
          </el-form-item>
          <el-form-item label="方法">
            <el-select v-model="currentStep.method">
              <el-option label="GET" value="GET" />
              <el-option label="POST" value="POST" />
              <el-option label="PUT" value="PUT" />
              <el-option label="DELETE" value="DELETE" />
            </el-select>
          </el-form-item>
          <el-form-item label="Headers">
            <el-input v-model="currentStep.headers" type="textarea" :rows="2" placeholder="JSON 对象，可用 ${token}" />
          </el-form-item>
          <el-form-item label="Query">
            <el-input v-model="currentStep.query" type="textarea" :rows="2" placeholder="JSON 对象或 querystring" />
          </el-form-item>
          <el-form-item label="Body">
            <el-input v-model="currentStep.body" type="textarea" :rows="3" placeholder="JSON" />
          </el-form-item>

          <div class="section-title">提取变量（给后续接口用{{ isChainEdit ? '' : '，可选' }}）</div>
          <div v-if="!currentStep.extracts.length" class="muted extract-empty">暂无提取</div>
          <div v-for="(item, index) in currentStep.extracts" :key="'ex-' + index" class="extract-row">
            <el-input v-model="item.as" placeholder="变量名，如 token" />
            <el-input v-model="item.path" placeholder="响应 JSON 路径，如 data.token" />
            <el-button type="text" style="color: #F56C6C;" @click="removeExtract(index)">删除</el-button>
          </div>
          <el-button type="text" icon="el-icon-plus" @click="addExtract">添加提取</el-button>

          <div class="section-title">{{ isChainEdit ? '该接口断言' : '2. 断言列表' }}</div>
          <div v-for="(item, index) in currentStep.assertions" :key="'as-' + index" class="assert-card">
            <div class="assert-head">
              <span class="assert-step">第 {{ index + 1 }} 步</span>
              <el-select v-model="item.type" style="width: 200px;" @change="onAssertionTypeChange(item)">
                <el-option label="HTTP 状态码" value="status" />
                <el-option label="接口返回" value="json" />
                <el-option label="数据库查询" value="db" />
                <el-option label="MongoDB（暂不支持）" value="mongo" disabled />
                <el-option label="Redis（暂不支持）" value="redis" disabled />
              </el-select>
              <span class="assert-ops">
                <el-button type="text" :disabled="index === 0" @click="moveAssertion(index, -1)">上移</el-button>
                <el-button type="text" :disabled="index === currentStep.assertions.length - 1" @click="moveAssertion(index, 1)">下移</el-button>
                <el-button type="text" style="color: #F56C6C;" :disabled="currentStep.assertions.length === 1" @click="removeAssertion(index)">删除</el-button>
              </span>
            </div>
            <div v-if="item.type === 'status'" class="assert-body">
              <span class="field-label">期望状态码</span>
              <el-input-number v-model="item.expectStatus" :min="100" :max="599" />
            </div>
            <div v-else-if="item.type === 'json'" class="assert-body">
              <el-input v-model="item.path" placeholder="JSON 路径，如 one.test 或 data.items.0.id" />
              <el-input v-model="item.expectText" placeholder="期望值；逗号表示多值；* 表示存在即可" />
            </div>
            <div v-else class="assert-body">
              <el-input v-model="item.sql" type="textarea" :rows="3" class="sql-input" placeholder="SELECT id FROM orders WHERE id = 1" />
              <p class="hint">不区分 MySQL / SQLite，只写一条带 WHERE 的 SELECT；查到行即通过。可用 $response.data.id 或 ${token}。</p>
            </div>
          </div>
          <el-button type="primary" plain icon="el-icon-plus" @click="addAssertion">添加断言</el-button>
          <el-button v-if="!isChainEdit" type="primary" plain icon="el-icon-plus" @click="addStep">添加接口</el-button>
          <p v-if="!isChainEdit" class="hint block-hint">默认一个接口；添加后可用 ${token} 让后面的接口依赖前面的返回。</p>

          <div class="section-title">{{ isChainEdit ? '执行策略' : '3. 执行策略' }}</div>
          <el-form-item label="失败即停">
            <el-switch v-model="editForm.stop_on_fail" />
            <span class="hint">{{ stopOnFailHint }}</span>
          </el-form-item>
        </div>
      </el-form>
      <div slot="footer">
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitEdit">保存</el-button>
      </div>
    </el-dialog>

    <el-dialog title="从需求生成" :visible.sync="draftVisible" width="640px" :close-on-click-modal="false">
      <el-form label-width="90px">
        <el-form-item label="需求" required>
          <el-input v-model="draftForm.requirement" type="textarea" :rows="5" maxlength="8000" placeholder="写明要覆盖的场景" />
        </el-form-item>
        <el-form-item label="Skill" required>
          <el-checkbox-group v-model="draftForm.skills">
            <el-checkbox v-for="item in skills" :key="item.id" :label="item.id">{{ item.name }}</el-checkbox>
          </el-checkbox-group>
          <p v-if="!skills.length" class="hint block-hint">没有可选的 Skill</p>
        </el-form-item>
      </el-form>
      <el-alert v-if="draftErrors.length" :closable="false" type="error" class="draft-errors">
        <div v-for="(item, index) in draftErrors" :key="index">{{ reviewErrorText(item) }}</div>
      </el-alert>
      <div slot="footer">
        <el-button @click="draftVisible = false">取消</el-button>
        <el-button type="primary" :loading="draftLoading" :disabled="draftLoading" @click="submitDraft">生成</el-button>
      </div>
    </el-dialog>

    <el-dialog title="调试用例" :visible.sync="debugVisible" width="420px">
      <p>用例：{{ debugForm.name }}</p>
      <el-form label-width="130px">
        <el-form-item label="本次失败即停">
          <el-switch v-model="debugForm.stop_on_fail" />
        </el-form-item>
      </el-form>
      <p class="hint">只影响这一轮每个接口内部的断言，不改用例默认，也不中断后面的接口。</p>
      <div slot="footer">
        <el-button @click="debugVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitDebug">开始调试</el-button>
      </div>
    </el-dialog>

    <el-dialog :title="scheduleMode ? '按组定时执行' : '按组立即执行'" :visible.sync="groupVisible" width="480px">
      <el-form :model="groupForm" label-width="130px">
        <el-form-item label="分组" required>
          <el-input v-model="groupForm.group" placeholder="group" />
        </el-form-item>
        <el-form-item v-if="scheduleMode" label="间隔">
          <el-input-number v-model="groupForm.schedule_time" :min="1" />
        </el-form-item>
        <el-form-item v-if="scheduleMode" label="单位">
          <el-select v-model="groupForm.schedule_unit">
            <el-option label="分钟" value="min" />
            <el-option label="小时" value="hour" />
            <el-option label="天" value="day" />
          </el-select>
        </el-form-item>
        <el-form-item label="本次失败即停">
          <el-switch v-model="groupForm.stop_on_fail" />
        </el-form-item>
      </el-form>
      <p class="hint">只作用于每个接口内部的断言；接口失败仍会继续跑后面的接口。不改各用例保存的默认值。</p>
      <div slot="footer">
        <el-button @click="groupVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitGroupRun">执行</el-button>
      </div>
    </el-dialog>

    <el-dialog title="停止定时任务" :visible.sync="stopVisible" width="420px">
      <el-input v-model="stopGroup" placeholder="group" />
      <div slot="footer">
        <el-button @click="stopVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitStop">停止</el-button>
      </div>
    </el-dialog>

    <el-drawer :title="resultTitle" :visible.sync="resultVisible" size="560px" direction="rtl" append-to-body>
      <div v-if="resultReport" class="result-wrap">
        <p v-if="isChainResult" class="muted">
          本轮失败即停 {{ resultReport.stop_on_fail ? '开' : '关' }} · 接口失败不会跳过后面的接口
        </p>
        <p v-else class="muted">
          HTTP {{ resultReport.status_code == null ? '-' : resultReport.status_code }} · 本轮失败即停 {{ resultReport.stop_on_fail ? '开' : '关' }}
        </p>
        <p v-if="resultReport.message">{{ resultReport.message }}</p>

        <el-collapse v-if="isChainResult" v-model="resultOpen">
          <el-collapse-item v-for="panel in resultPanels" :key="panel.seq" :name="String(panel.seq)">
            <template slot="title">
              <span class="result-iface-title">
                <span>{{ panel.seq }} {{ panel.name }}</span>
                <el-tag :type="stepTag(panel)" size="mini">{{ panel.result }}</el-tag>
                <span class="muted">HTTP {{ panel.status_code == null ? '-' : panel.status_code }}</span>
                <span v-if="panel.extracts" class="muted">抽出 {{ panel.extracts }}</span>
              </span>
            </template>
            <p v-if="panel.message" class="muted">{{ panel.message }}</p>
            <el-table :data="panel.assertions" :row-class-name="resultRowClassFor(panel.failed_step)" border>
              <el-table-column prop="seq" label="步" width="50" />
              <el-table-column label="类型" width="90">
                <template slot-scope="{ row }">{{ typeLabel(row.type) }}</template>
              </el-table-column>
              <el-table-column label="结果" width="70">
                <template slot-scope="{ row }">
                  <el-tag :type="stepTag(row)" size="mini">{{ row.result }}</el-tag>
                </template>
              </el-table-column>
              <el-table-column prop="expect" label="期望" min-width="90" show-overflow-tooltip />
              <el-table-column prop="actual" label="实际" min-width="90" show-overflow-tooltip />
              <el-table-column prop="message" label="说明" min-width="140" show-overflow-tooltip />
            </el-table>
          </el-collapse-item>
        </el-collapse>

        <el-table v-else :data="resultSteps" :row-class-name="resultRowClass" border>
          <el-table-column prop="seq" label="步" width="50" />
          <el-table-column label="类型" width="90">
            <template slot-scope="{ row }">{{ typeLabel(row.type) }}</template>
          </el-table-column>
          <el-table-column label="结果" width="70">
            <template slot-scope="{ row }">
              <el-tag :type="stepTag(row)" size="mini">{{ row.result }}</el-tag>
            </template>
          </el-table-column>
          <el-table-column prop="expect" label="期望" min-width="90" show-overflow-tooltip />
          <el-table-column prop="actual" label="实际" min-width="90" show-overflow-tooltip />
          <el-table-column prop="message" label="说明" min-width="140" show-overflow-tooltip />
        </el-table>
      </div>
      <p v-else class="result-wrap muted">没有可解析的执行详情</p>
    </el-drawer>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { addApiCase, delApiCase, exeTesting, generateReviewCases, getApiCaseList, listReviewSkills, singleInterfaceTest, stopTesting } from '@/api/automation'
import {
  assertionSummary,
  caseToForm,
  chainCount,
  createEmptyCase,
  emptyAssertion,
  emptyExtract,
  emptyStep,
  findDbWithoutWhere,
  findIncompleteExtract,
  formToStep,
  isChainCase,
  isChainReport,
  lastResultText,
  parseReport,
  resultInterfacePanels,
  resultSteps as buildResultSteps,
  resultTitle as buildResultTitle,
  stepDisplayName,
  typeLabel
} from '@/utils/assertion'
import { canOperate as checkCanOperate, parseJsonOrRaw } from '@/utils/permission'
import { generationErrorText, reviewErrorText, takeApiDraft } from '@/utils/review'

export default {
  name: 'Automation',
  data() {
    return {
      list: [],
      total: 0,
      listLoading: false,
      submitLoading: false,
      query: {
        group: '',
        page: 1,
        size: 10
      },
      editVisible: false,
      editForm: createEmptyCase(),
      editRules: {
        name: [{ required: true, message: '请输入名称', trigger: 'blur' }]
      },
      debugVisible: false,
      debugForm: {
        name: '',
        stop_on_fail: false
      },
      groupVisible: false,
      scheduleMode: false,
      groupForm: {
        group: '',
        schedule_time: 5,
        schedule_unit: 'min',
        stop_on_fail: false
      },
      stopVisible: false,
      stopGroup: '',
      generationDisabled: false,
      skills: [],
      draftVisible: false,
      draftLoading: false,
      draftForm: {
        requirement: '',
        skills: []
      },
      draftErrors: [],
      resultVisible: false,
      resultCase: null,
      resultReport: null,
      resultOpen: [],
      pendingResultName: '',
      timer: null
    }
  },
  computed: {
    ...mapGetters(['roles', 'name']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    isChainEdit() {
      return !!(this.editForm.steps && this.editForm.steps.length > 1)
    },
    currentStep() {
      const steps = this.editForm.steps || []
      return steps[this.editForm.activeStep] || steps[0] || null
    },
    stopOnFailHint() {
      if (this.editForm.stop_on_fail) {
        return '开：该接口断言失败后立即停止本接口后续断言，后面的接口仍会跑'
      }
      return '关：断言失败后继续执行该接口后续断言（默认）'
    },
    resultTitle() {
      const status = this.resultCase && this.resultCase.status
      return buildResultTitle(this.resultReport, status)
    },
    resultSteps() {
      return buildResultSteps(this.resultReport)
    },
    isChainResult() {
      return isChainReport(this.resultReport)
    },
    resultPanels() {
      return resultInterfacePanels(this.resultReport)
    }
  },
  created() {
    this.fetchList()
    this.consumePendingDraft()
  },
  beforeDestroy() {
    this.clearTimer()
  },
  methods: {
    assertionSummary,
    chainCount,
    isChainCase,
    lastResultText,
    stepDisplayName,
    typeLabel,
    emptyEdit() {
      return createEmptyCase()
    },
    isRunning(row) {
      return !!(row && row.status === 'running')
    },
    statusType(status) {
      if (status === 'PASS') return 'success'
      if (status === 'Failed') return 'danger'
      if (status === 'running') return 'warning'
      return 'info'
    },
    hasResult(row) {
      return !!parseReport(row && row.last_response)
    },
    fetchList() {
      this.listLoading = true
      const params = {
        page: this.query.page,
        size: this.query.size
      }
      if (this.query.group) {
        params.group = this.query.group
      }
      getApiCaseList(params).then(res => {
        this.list = res.data || []
        this.total = res.totalAccount || 0
        this.listLoading = false
        this.watchRunning()
        this.maybeOpenPendingResult()
      }).catch(() => {
        this.listLoading = false
      })
    },
    watchRunning() {
      const running = this.list.some(item => item.status === 'running')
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
    maybeOpenPendingResult() {
      if (!this.pendingResultName) {
        return
      }
      const row = this.list.find(item => item.name === this.pendingResultName)
      if (row && (row.status === 'PASS' || row.status === 'Failed')) {
        this.openResult(row)
        this.pendingResultName = ''
      }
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
    reviewErrorText,
    openReview() {
      const query = {}
      if (this.query.group) {
        query.group = this.query.group
      }
      this.$router.push({ path: '/automation/review', query: query })
    },
    openDraft() {
      this.draftForm = {
        requirement: '',
        skills: []
      }
      this.draftErrors = []
      this.draftVisible = true
      if (this.skills.length) {
        return
      }
      listReviewSkills().then(res => {
        this.skills = res.data || []
      }).catch(() => {})
    },
    submitDraft() {
      const requirement = (this.draftForm.requirement || '').trim()
      const skills = this.draftForm.skills || []
      if (!requirement || !skills.length) {
        this.$message.warning('请填写需求，并至少选一个 Skill')
        return
      }
      this.draftLoading = true
      this.draftErrors = []
      generateReviewCases({
        requirement: requirement,
        skills: skills
      }).then(res => {
        const data = res.data || {}
        this.draftLoading = false
        if (!data.valid) {
          this.draftErrors = data.errors || []
          return
        }
        const cases = data.cases || []
        if (!cases.length) {
          this.$message.warning('没有生成用例')
          return
        }
        const query = {
          focus: cases.map(item => item.id).join(',')
        }
        if (this.query.group) {
          query.group = this.query.group
        }
        this.draftVisible = false
        this.$router.push({ path: '/automation/review', query: query })
      }).catch(error => {
        this.draftLoading = false
        const text = generationErrorText(error)
        if (text === '未开启生成') {
          this.generationDisabled = true
          this.draftVisible = false
        }
        this.$message.error(text)
      })
    },
    consumePendingDraft() {
      const draft = takeApiDraft()
      if (draft) {
        this.applyDraft(draft)
      }
    },
    applyDraft(item) {
      if (!item) {
        return
      }
      const form = caseToForm({
        name: item.name,
        group: item.group,
        stop_on_fail: item.stop_on_fail,
        renamed_from: item.renamed_from,
        steps: item.steps
      })
      form.id = null
      this.editForm = form
      this.draftVisible = false
      this.editVisible = true
      this.$nextTick(() => {
        if (this.$refs.editForm) {
          this.$refs.editForm.clearValidate()
        }
      })
    },
    openEdit(row) {
      if (this.isRunning(row)) {
        this.$message.warning('执行中，不能编辑')
        return
      }
      this.editForm = row ? caseToForm(row) : this.emptyEdit()
      this.editVisible = true
      this.$nextTick(() => {
        if (this.$refs.editForm) {
          this.$refs.editForm.clearValidate()
        }
      })
    },
    addStep() {
      const current = this.currentStep
      const next = emptyStep(current && current.host)
      next.uri = ''
      next.name = ''
      this.editForm.steps.push(next)
      this.editForm.activeStep = this.editForm.steps.length - 1
    },
    removeStep(index) {
      if (this.editForm.steps.length === 1) {
        return
      }
      this.editForm.steps.splice(index, 1)
      if (this.editForm.activeStep >= this.editForm.steps.length) {
        this.editForm.activeStep = this.editForm.steps.length - 1
      }
    },
    moveStep(delta) {
      const index = this.editForm.activeStep
      const target = index + delta
      const list = this.editForm.steps
      if (target < 0 || target >= list.length) {
        return
      }
      const current = list[index]
      this.$set(list, index, list[target])
      this.$set(list, target, current)
      this.editForm.activeStep = target
    },
    addExtract() {
      if (!this.currentStep) {
        return
      }
      this.currentStep.extracts.push(emptyExtract())
    },
    removeExtract(index) {
      this.currentStep.extracts.splice(index, 1)
    },
    onAssertionTypeChange(item) {
      const next = emptyAssertion(item.type)
      Object.keys(next).forEach(key => {
        item[key] = next[key]
      })
    },
    addAssertion() {
      this.currentStep.assertions.push(emptyAssertion('json'))
    },
    removeAssertion(index) {
      this.currentStep.assertions.splice(index, 1)
    },
    moveAssertion(index, delta) {
      const target = index + delta
      const list = this.currentStep.assertions
      if (target < 0 || target >= list.length) {
        return
      }
      const current = list[index]
      this.$set(list, index, list[target])
      this.$set(list, target, current)
    },
    submitEdit() {
      this.$refs.editForm.validate(valid => {
        if (!valid) return
        const incomplete = findIncompleteExtract(this.editForm.steps)
        if (incomplete) {
          this.$message.warning('提取变量需要同时填写变量名和 JSON 路径')
          return
        }
        const dbWithoutWhere = findDbWithoutWhere(this.editForm.steps)
        if (dbWithoutWhere) {
          this.$message.warning('数据库断言的 SQL 必须是一条带 WHERE 的 SELECT')
          return
        }
        this.submitLoading = true
        const steps = this.editForm.steps.map(item => formToStep(item, parseJsonOrRaw))
        const first = steps[0] || {}
        const payload = {
          name: this.editForm.name,
          group: this.editForm.group,
          host: first.host,
          uri: first.uri,
          method: first.method,
          headers: first.headers,
          query: first.query,
          body: first.body,
          stop_on_fail: !!this.editForm.stop_on_fail,
          assertions: first.assertions || [],
          steps: steps
        }
        addApiCase(payload).then(() => {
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
      this.$confirm(`确认删除用例 ${row.name}？`, '提示', { type: 'warning' }).then(() => {
        return delApiCase({ name: row.name })
      }).then(() => {
        this.$message.success('已删除')
        this.fetchList()
      }).catch(() => {})
    },
    openDebug(row) {
      if (this.isRunning(row)) {
        this.$message.warning('执行中，不能调试')
        return
      }
      this.debugForm = {
        name: row.name,
        stop_on_fail: !!row.stop_on_fail
      }
      this.debugVisible = true
    },
    submitDebug() {
      this.submitLoading = true
      singleInterfaceTest({
        name: this.debugForm.name,
        accounts: this.name,
        stop_on_fail: !!this.debugForm.stop_on_fail
      }).then(() => {
        this.$message.success('已提交调试，完成后自动打开结果')
        this.pendingResultName = this.debugForm.name
        this.debugVisible = false
        this.submitLoading = false
        this.fetchList()
      }).catch(() => {
        this.submitLoading = false
      })
    },
    openGroupRun(schedule) {
      this.scheduleMode = schedule
      this.groupForm.group = this.query.group || ''
      this.groupForm.stop_on_fail = false
      this.groupVisible = true
    },
    submitGroupRun() {
      if (!this.groupForm.group) {
        this.$message.warning('请填写分组')
        return
      }
      const payload = {
        group: this.groupForm.group,
        accounts: this.name,
        stop_on_fail: !!this.groupForm.stop_on_fail
      }
      if (this.scheduleMode) {
        payload.schedule_time = this.groupForm.schedule_time
        payload.schedule_unit = this.groupForm.schedule_unit
      }
      this.submitLoading = true
      exeTesting(payload).then(() => {
        this.$message.success('已提交执行')
        this.groupVisible = false
        this.submitLoading = false
        this.fetchList()
      }).catch(() => {
        this.submitLoading = false
      })
    },
    openStop() {
      this.stopGroup = this.query.group || ''
      this.stopVisible = true
    },
    submitStop() {
      if (!this.stopGroup) {
        this.$message.warning('请填写分组')
        return
      }
      this.submitLoading = true
      stopTesting({ group: this.stopGroup }).then(() => {
        this.$message.success('已停止定时任务')
        this.stopVisible = false
        this.submitLoading = false
      }).catch(() => {
        this.submitLoading = false
      })
    },
    openResult(row) {
      this.resultCase = row
      this.resultReport = parseReport(row.last_response)
      if (isChainReport(this.resultReport)) {
        this.resultOpen = (this.resultReport.steps || []).map(item => String(item.seq == null ? '' : item.seq))
      } else {
        this.resultOpen = []
      }
      this.resultVisible = true
    },
    stepTag(row) {
      if (row.result === '通过') return 'success'
      if (row.result === '失败') return 'danger'
      if (row.result === '跳过') return 'info'
      return ''
    },
    resultRowClass({ row }) {
      if (this.resultReport && row.seq === this.resultReport.failed_step) {
        return 'is-failed-step'
      }
      return ''
    },
    resultRowClassFor(failedStep) {
      return ({ row }) => {
        if (failedStep && row.seq === failedStep) {
          return 'is-failed-step'
        }
        return ''
      }
    }
  }
}
</script>

<style scoped>
.filter-bar {
  margin-bottom: 16px;
}
.filter-bar > * {
  margin-right: 8px;
  margin-bottom: 8px;
}
.name-flag {
  margin-left: 6px;
}
.muted {
  color: #909399;
  font-size: 12px;
}
.section-title {
  margin: 8px 0 12px;
  font-weight: 600;
  color: #303133;
}
.step-tabs {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  margin: 4px 0 16px;
  padding-bottom: 8px;
  border-bottom: 1px solid #ebeef5;
}
.step-tab {
  margin: 0 8px 8px 0;
  padding: 6px 14px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  background: #fff;
  color: #606266;
  cursor: pointer;
  line-height: 1.4;
}
.step-tab.active {
  border-color: #409eff;
  background: #ecf5ff;
  color: #409eff;
}
.step-head {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}
.step-head .section-title {
  margin: 0;
}
.extract-row {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}
.extract-row .el-input {
  margin-right: 8px;
}
.extract-empty {
  margin-bottom: 8px;
}
.assert-card {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #ebeef5;
  background: #fafafa;
}
.assert-head {
  display: flex;
  align-items: center;
  margin-bottom: 10px;
}
.assert-step {
  margin-right: 10px;
  font-weight: 600;
}
.assert-ops {
  margin-left: auto;
}
.assert-body > * {
  margin-bottom: 8px;
}
.sql-input >>> textarea {
  font-family: Menlo, Monaco, Consolas, monospace;
}
.field-label {
  color: #606266;
  font-size: 13px;
}
.hint {
  margin-left: 8px;
  color: #909399;
  font-size: 12px;
}
.block-hint {
  display: block;
  margin: 6px 0 0;
}
.result-wrap {
  padding: 0 16px 24px;
}
.draft-errors {
  margin-top: 12px;
}
.result-iface-title {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.result-iface-title > * {
  margin-right: 8px;
}
</style>

<style>
.edit-case-dialog .el-dialog__body {
  max-height: 72vh;
  overflow-y: auto;
}
.is-failed-step td {
  background: #fef0f0 !important;
}
</style>
