<template>
  <div v-loading="loading" class="app-container">
    <div class="filter-bar">
      <el-button icon="el-icon-back" @click="$router.push('/ui/cases')">返回列表</el-button>
      <el-button v-if="form.last_run_id" type="text" @click="$router.push('/ui/runs/' + form.last_run_id)">上次报告</el-button>
    </div>

    <el-alert v-if="missing" :closable="false" type="warning" title="没有这条用例" show-icon />
    <el-alert v-else-if="form.status === 'running'" :closable="false" type="warning" title="用例正在执行，先停止或等它跑完再保存" show-icon />

    <el-alert v-if="errors.length" :closable="false" type="error" class="error-banner">
      <div v-for="item in errors" :key="item.path + item.message">
        <el-button type="text" @click="focusError(item.path)">{{ item.path || '用例' }}</el-button>
        {{ item.message }}
      </div>
    </el-alert>

    <el-form v-if="!missing" label-width="110px" class="case-meta">
      <el-form-item label="名称" required :error="fieldError('name')">
        <el-input v-model="form.name" maxlength="100" :disabled="!canOperate" />
      </el-form-item>
      <el-form-item label="分组" :error="fieldError('group')">
        <el-input v-model="form.group" maxlength="100" placeholder="可空，这一期不能按组执行" :disabled="!canOperate" />
      </el-form-item>
      <el-form-item label="项目" required :error="fieldError('project_id')">
        <el-select v-model="form.project_id" placeholder="选择项目" :disabled="!canOperate" style="width: 240px;">
          <el-option v-for="item in projects" :key="item.id" :label="item.name" :value="item.id" />
        </el-select>
      </el-form-item>
      <el-form-item label="浏览器" :error="fieldError('browser')">
        <el-select v-model="form.browser" :disabled="!canOperate">
          <el-option label="跟项目" value="" />
          <el-option label="Chromium" value="chromium" />
        </el-select>
      </el-form-item>
      <el-form-item label="失败后停止">
        <el-switch v-model="form.stop_on_fail" :disabled="!canOperate" />
        <span class="hint">{{ form.stop_on_fail ? '这一步失败后，后面的步骤不再执行' : '失败后继续做后面的步骤，整条用例仍算失败' }}</span>
      </el-form-item>
    </el-form>

    <div v-if="!missing" class="editor">
      <div class="step-rail">
        <button
          v-for="(step, index) in form.steps"
          :key="step.uid"
          type="button"
          :class="['step-tab', { active: active === index }]"
          @click="active = index"
        >
          {{ index + 1 }} {{ stepTitle(step, index) }}
        </button>
        <el-button v-if="canOperate" type="text" icon="el-icon-plus" :disabled="form.steps.length >= 50" @click="addStep">添加步骤</el-button>
      </div>

      <div v-if="current" class="step-main">
        <div class="step-head">
          <div class="section-title">步骤 {{ active + 1 }}</div>
          <span v-if="canOperate" class="step-ops">
            <el-button type="text" :disabled="active === 0" @click="moveStep(-1)">上移</el-button>
            <el-button type="text" :disabled="active === form.steps.length - 1" @click="moveStep(1)">下移</el-button>
            <el-button type="text" style="color: #F56C6C;" :disabled="form.steps.length === 1" @click="removeStep">删除</el-button>
          </span>
        </div>

        <el-form label-width="110px" :disabled="!canOperate">
          <el-form-item label="名称">
            <el-input v-model="current.name" maxlength="100" placeholder="可空" />
          </el-form-item>
          <el-form-item label="动作">
            <el-select v-model="current.action">
              <el-option v-for="item in actionOptions" :key="item.value" :label="item.label" :value="item.value" />
            </el-select>
          </el-form-item>

          <el-form-item v-if="current.action === 'goto'" label="路径" :error="fieldError(specPath('path'))">
            <el-input v-model="current.path" placeholder="/login，或以项目同 host 的绝对地址" />
          </el-form-item>

          <template v-if="usesLocator">
            <el-form-item label="定位方式">
              <el-select v-model="current.locatorBy">
                <el-option v-for="item in locatorOptions" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
              <span class="hint">优先用 data-testid</span>
            </el-form-item>
            <el-form-item v-if="current.locatorBy === 'role'" label="role" :error="fieldError(specPath('locator'))">
              <el-input v-model="current.locatorRole" placeholder="button" style="width: 160px; margin-right: 8px;" />
              <el-input v-model="current.locatorName" placeholder="名称，如 登录" style="width: 220px;" />
            </el-form-item>
            <el-form-item v-else label="定位值" :error="fieldError(specPath('locator'))">
              <el-input v-model="current.locatorValue" :placeholder="locatorPlaceholder" />
            </el-form-item>
          </template>

          <el-form-item v-if="current.action === 'fill'" label="输入" :error="fieldError(specPath('value'))">
            <el-input v-model="current.value" placeholder="可写 ${account}，允许空串" />
          </el-form-item>
          <el-form-item v-if="current.action === 'press'" label="按键" :error="fieldError(specPath('key'))">
            <el-input v-model="current.key" placeholder="Enter 或 Shift+Enter" />
            <p class="hint block-hint">只允许字母、数字和 +。</p>
          </el-form-item>

          <template v-if="current.action === 'expect'">
            <el-form-item label="断言" :error="fieldError(specPath('kind'))">
              <el-select v-model="current.expectKind">
                <el-option v-for="item in expectOptions" :key="item.value" :label="item.label" :value="item.value" />
              </el-select>
            </el-form-item>
            <el-form-item v-if="current.expectKind === 'url'" label="地址" :error="fieldError(specPath('url'))">
              <el-input v-model="current.expectUrl" placeholder="可写 **/trade" />
            </el-form-item>
            <el-form-item v-if="current.expectKind === 'text'" label="文案" :error="fieldError(specPath('text'))">
              <el-input v-model="current.expectText" placeholder="页面上出现这段文案" />
              <el-checkbox v-model="current.expectExact" style="margin-left: 8px;">完全匹配</el-checkbox>
            </el-form-item>
          </template>

          <el-form-item v-if="current.action === 'screenshot'" label="名称" :error="fieldError(specPath('name'))">
            <el-input v-model="current.screenshotName" maxlength="40" placeholder="可空，只允许字母、数字、_ 和 -" />
          </el-form-item>

          <template v-if="current.action === 'http'">
            <el-form-item label="方法" :error="fieldError(specPath('method'))">
              <el-select v-model="current.httpMethod">
                <el-option v-for="item in httpMethods" :key="item" :label="item" :value="item" />
              </el-select>
            </el-form-item>
            <el-form-item label="URL" :error="fieldError(specPath('url'))">
              <el-input v-model="current.httpUrl" placeholder="${base_url}/api/buying-power" />
              <p class="hint block-hint">可用项目密钥、${base_url}，以及前面接口步骤提取的变量。</p>
            </el-form-item>
            <el-form-item label="Headers" :error="fieldError(specPath('headers'))">
              <el-input v-model="current.httpHeaders" type="textarea" :rows="2" />
            </el-form-item>
            <el-form-item label="Query" :error="fieldError(specPath('query'))">
              <el-input v-model="current.httpQuery" type="textarea" :rows="2" />
            </el-form-item>
            <el-form-item label="Body" :error="fieldError(specPath('body'))">
              <el-input v-model="current.httpBody" type="textarea" :rows="3" placeholder="JSON，留空表示 null" />
            </el-form-item>
            <div class="section-title">断言</div>
            <div v-for="(item, index) in current.httpAssertions" :key="'assert-' + index" class="inline-row">
              <el-select v-model="item.type" style="width: 120px;">
                <el-option label="状态码" value="status" />
                <el-option label="JSON" value="json" />
              </el-select>
              <el-input-number v-if="item.type === 'status'" v-model="item.expectStatus" :min="100" :max="599" />
              <template v-else>
                <el-input v-model="item.path" placeholder="点路径，如 buyingPower" />
                <el-input v-model="item.expectText" placeholder="期望值，* 表示存在即可" />
              </template>
              <el-button type="text" style="color: #F56C6C;" @click="current.httpAssertions.splice(index, 1)">删除</el-button>
            </div>
            <el-button type="text" icon="el-icon-plus" @click="current.httpAssertions.push(emptyHttpAssertion('status'))">添加断言</el-button>
            <div class="section-title">提取</div>
            <p class="hint block-hint">本步断言通过之后，下一步才能用。名字不能和项目密钥重名。</p>
            <div v-for="(item, index) in current.httpExtracts" :key="'extract-' + index" class="inline-row">
              <el-input v-model="item.as" placeholder="变量名" />
              <el-input v-model="item.path" placeholder="JSON 路径" />
              <el-button type="text" style="color: #F56C6C;" @click="current.httpExtracts.splice(index, 1)">删除</el-button>
            </div>
            <el-button type="text" icon="el-icon-plus" @click="current.httpExtracts.push({ as: '', path: '' })">添加提取</el-button>
          </template>
        </el-form>

        <div v-if="lastShotUrl" class="last-shot">
          <div class="section-title">上一次现场</div>
          <img :src="lastShotUrl" alt="上一次现场">
        </div>
      </div>
    </div>

    <div v-if="!missing && canOperate" class="footer-bar">
      <el-button type="primary" :loading="saving" :disabled="form.status === 'running'" @click="save(false)">保存</el-button>
      <el-button type="success" :loading="saving" :disabled="form.status === 'running'" @click="save(true)">保存并调试</el-button>
    </div>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { createCase, getCase, getRun, listAllProjects, runCase, uiRunFileUrl, updateCase, validateCase } from '@/api/ui'
import { canOperate as checkCanOperate } from '@/utils/permission'
import {
  ACTION_OPTIONS,
  EXPECT_OPTIONS,
  HTTP_METHODS,
  LOCATOR_OPTIONS,
  caseFromApi,
  caseToPayload,
  emptyCaseForm,
  emptyHttpAssertion,
  emptyStep,
  readErrors,
  stepTitle
} from '@/utils/uiCase'

export default {
  name: 'UiCaseEdit',
  data() {
    return {
      loading: false,
      saving: false,
      missing: false,
      projects: [],
      form: emptyCaseForm(),
      active: 0,
      errors: [],
      lastRun: null,
      actionOptions: ACTION_OPTIONS,
      locatorOptions: LOCATOR_OPTIONS,
      expectOptions: EXPECT_OPTIONS,
      httpMethods: HTTP_METHODS
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    isNew() {
      return this.$route.params.id === 'new'
    },
    current() {
      return this.form.steps[this.active] || null
    },
    usesLocator() {
      const step = this.current
      if (!step) {
        return false
      }
      if (step.action === 'click' || step.action === 'fill' || step.action === 'press') {
        return true
      }
      return step.action === 'expect' && (step.expectKind === 'visible' || step.expectKind === 'hidden')
    },
    locatorPlaceholder() {
      if (!this.current) {
        return ''
      }
      if (this.current.locatorBy === 'css') {
        return '不能包含 javascript:'
      }
      if (this.current.locatorBy === 'text') {
        return '可见文案'
      }
      return 'data-testid'
    },
    lastShotUrl() {
      const step = this.current
      const run = this.lastRun
      if (!step || !run || !step.originSeq || run.status === 'running') {
        return ''
      }
      const summary = run.summary || {}
      const found = (summary.steps || []).find(item => item.seq === step.originSeq)
      const shot = found && found.screenshot
      if (!shot || (run.files || []).indexOf(shot) === -1) {
        return ''
      }
      return uiRunFileUrl(run.id, shot)
    }
  },
  created() {
    listAllProjects().then(rows => {
      this.projects = rows
    }).catch(() => {})
    this.load()
  },
  methods: {
    emptyHttpAssertion,
    stepTitle,
    load() {
      if (this.isNew) {
        this.form = emptyCaseForm()
        this.active = 0
        this.missing = false
        return
      }
      this.loading = true
      getCase(this.$route.params.id).then(res => {
        this.form = caseFromApi(res.data || {})
        this.active = 0
        this.missing = false
        this.loading = false
        this.loadLastRun()
      }).catch(() => {
        this.missing = true
        this.loading = false
      })
    },
    loadLastRun() {
      if (!this.form.last_run_id || this.form.status === 'running') {
        this.lastRun = null
        return
      }
      getRun(this.form.last_run_id).then(res => {
        this.lastRun = res.data || null
      }).catch(() => {
        this.lastRun = null
      })
    },
    specPath(field) {
      return 'steps[' + this.active + '].spec.' + field
    },
    fieldError(path) {
      const hit = this.errors.find(item => item.path === path)
      return hit ? hit.message : ''
    },
    focusError(path) {
      const match = /^steps\[(\d+)\]/.exec(path || '')
      if (match) {
        this.active = Number(match[1])
      }
    },
    addStep() {
      this.form.steps.push(emptyStep({ path: '' }))
      this.active = this.form.steps.length - 1
    },
    removeStep() {
      if (this.form.steps.length === 1) {
        return
      }
      this.form.steps.splice(this.active, 1)
      if (this.active >= this.form.steps.length) {
        this.active = this.form.steps.length - 1
      }
    },
    moveStep(delta) {
      const target = this.active + delta
      const list = this.form.steps
      if (target < 0 || target >= list.length) {
        return
      }
      const current = list[this.active]
      this.$set(list, this.active, list[target])
      this.$set(list, target, current)
      this.active = target
    },
    save(andRun) {
      if (this.form.status === 'running') {
        this.$message.warning('用例正在执行')
        return
      }
      const built = caseToPayload(this.form)
      if (built.errors.length) {
        this.errors = built.errors
        this.focusError(built.errors[0].path)
        return
      }
      this.saving = true
      this.errors = []
      validateCase(built.payload).then(res => {
        const data = res.data || {}
        if (!data.valid) {
          this.errors = data.errors || []
          if (this.errors.length) {
            this.focusError(this.errors[0].path)
          }
          this.saving = false
          return null
        }
        if (this.isNew || !this.form.id) {
          return createCase(built.payload)
        }
        return updateCase(this.form.id, built.payload)
      }).then(res => {
        if (!res) {
          return
        }
        const saved = caseFromApi(res.data || {})
        this.form = saved
        if (andRun) {
          return runCase(saved.id).then(runRes => {
            const runId = runRes.data && runRes.data.run_id
            this.saving = false
            if (runId) {
              this.$router.push('/ui/runs/' + runId)
            }
          })
        }
        this.$message.success('已保存')
        this.saving = false
        if (this.isNew) {
          this.$router.replace('/ui/cases/' + saved.id)
        }
      }).catch(error => {
        const apiErrors = readErrors(error)
        if (apiErrors.length) {
          this.errors = apiErrors
          this.focusError(apiErrors[0].path)
        }
        this.saving = false
      })
    }
  }
}
</script>

<style scoped>
.filter-bar {
  margin-bottom: 16px;
}
.error-banner {
  margin-bottom: 16px;
}
.case-meta {
  max-width: 720px;
}
.editor {
  display: flex;
  align-items: flex-start;
}
.step-rail {
  width: 220px;
  flex: none;
  margin-right: 16px;
}
.step-tab {
  display: block;
  width: 100%;
  margin: 0 0 8px;
  padding: 8px 10px;
  border: 1px solid #dcdfe6;
  border-radius: 4px;
  background: #fff;
  color: #606266;
  text-align: left;
  cursor: pointer;
}
.step-tab.active {
  border-color: #409eff;
  background: #ecf5ff;
  color: #409eff;
}
.step-main {
  flex: 1;
  min-width: 0;
}
.step-head {
  display: flex;
  align-items: center;
}
.step-ops {
  margin-left: auto;
}
.section-title {
  margin: 8px 0 12px;
  font-weight: 600;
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
.inline-row {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}
.inline-row > * {
  margin-right: 8px;
}
.inline-row .el-input {
  flex: 1;
}
.last-shot img {
  max-width: 100%;
  border: 1px solid #ebeef5;
}
.footer-bar {
  margin-top: 16px;
}
</style>
