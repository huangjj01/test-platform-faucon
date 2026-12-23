<template>
  <div class="app-container">
    <div class="filter-bar">
      <el-button v-if="canOperate" type="primary" icon="el-icon-plus" @click="openCreate">新建项目</el-button>
    </div>

    <el-table v-loading="listLoading" :data="list" border fit>
      <el-table-column prop="name" label="名称" min-width="140" show-overflow-tooltip />
      <el-table-column prop="base_url" label="地址" min-width="220" show-overflow-tooltip />
      <el-table-column prop="browser" label="浏览器" width="110" />
      <el-table-column label="登录态" width="90">
        <template slot-scope="{ row }">{{ row.has_storage_state ? '已上传' : '无' }}</template>
      </el-table-column>
      <el-table-column label="密钥" min-width="160" show-overflow-tooltip>
        <template slot-scope="{ row }">{{ (row.secret_names || []).join('、') || '—' }}</template>
      </el-table-column>
      <el-table-column v-if="canOperate" label="操作" width="140" fixed="right">
        <template slot-scope="{ row }">
          <el-button type="text" @click="openEdit(row)">编辑</el-button>
          <el-button type="text" style="color: #F56C6C;" @click="handleDelete(row)">删除</el-button>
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
      :title="form.id ? '编辑项目' : '新建项目'"
      :visible.sync="visible"
      width="920px"
      top="4vh"
      @closed="resetDialog"
    >
      <div class="project-grid">
        <div>
          <el-form label-width="120px">
            <el-form-item label="名称" required :error="fieldError('name')">
              <el-input v-model="form.name" maxlength="64" placeholder="团队内唯一" />
            </el-form-item>
            <el-form-item label="地址" required :error="fieldError('base_url')">
              <el-input v-model="form.base_url" placeholder="https://uat.example/trade" />
            </el-form-item>
            <el-form-item label="浏览器" :error="fieldError('browser')">
              <el-select v-model="form.browser">
                <el-option label="Chromium" value="chromium" />
              </el-select>
            </el-form-item>
            <el-form-item label="视口宽" :error="fieldError('viewport_width')">
              <el-input-number v-model="form.viewport_width" :min="320" :max="1920" />
            </el-form-item>
            <el-form-item label="视口高" :error="fieldError('viewport_height')">
              <el-input-number v-model="form.viewport_height" :min="480" :max="1200" />
            </el-form-item>
            <el-form-item label="登录路径" :error="fieldError('login_path')">
              <el-input v-model="form.login_path" placeholder="/login，可空" />
              <p class="hint block-hint">有登录态且填了登录路径时，开跑前如果落在该路径上，报告结论是环境失败「登录态失效」。</p>
            </el-form-item>
            <el-form-item label="无头" :error="fieldError('headless')">
              <el-switch v-model="form.headless" />
            </el-form-item>
            <el-form-item label="单步超时" :error="fieldError('action_timeout_ms')">
              <el-input-number v-model="form.action_timeout_ms" :min="1000" :max="120000" :step="1000" />
              <span class="hint">毫秒</span>
            </el-form-item>
            <el-form-item label="用例超时" :error="fieldError('case_timeout_s')">
              <el-input-number v-model="form.case_timeout_s" :min="30" :max="900" />
              <span class="hint">秒</span>
            </el-form-item>
            <el-form-item label="登录态">
              <el-tag v-if="form.has_storage_state" size="mini" type="success">已上传</el-tag>
              <el-input v-model="storageText" type="textarea" :rows="6" placeholder="粘贴 Playwright storage state JSON，保存前会检查是对象" />
              <div class="secret-ops">
                <el-button size="mini" :disabled="!form.id" :loading="storageLoading" @click="saveStorage">保存登录态</el-button>
                <el-button v-if="form.has_storage_state" size="mini" type="text" style="color: #F56C6C;" @click="clearStorage">清除</el-button>
              </div>
              <p v-if="!form.id" class="hint block-hint">先保存项目，再上传登录态。</p>
            </el-form-item>
          </el-form>
        </div>
        <div>
          <div class="section-title">密钥</div>
          <p class="hint block-hint">只显示名字。用例里写成 ${account}。修改时输入框留空表示不改。</p>
          <div v-if="!(form.secret_names || []).length" class="muted">还没有密钥</div>
          <div v-for="name in form.secret_names" :key="name" class="secret-row">
            <span class="secret-name">{{ name }}</span>
            <el-input v-model="secretDrafts[name]" type="password" show-password placeholder="留空表示不改" />
            <el-button type="text" :disabled="!secretDrafts[name]" @click="saveSecret(name, secretDrafts[name])">覆盖</el-button>
            <el-button type="text" style="color: #F56C6C;" @click="removeSecret(name)">删除</el-button>
          </div>
          <div class="secret-row">
            <el-input v-model="newSecret.name" placeholder="名字，如 account" :disabled="!form.id" />
            <el-input v-model="newSecret.value" type="password" show-password placeholder="值" :disabled="!form.id" />
            <el-button type="text" :disabled="!form.id" @click="addSecret">添加</el-button>
          </div>

          <div class="section-title">作业说明</div>
          <p class="job-note">浏览器固定 Chromium。</p>
          <p class="job-note">单步超时 {{ form.action_timeout_ms }} 毫秒，整条用例超时 {{ form.case_timeout_s }} 秒。</p>
          <p class="job-note">{{ form.headless ? '无头运行。' : '有界面运行。' }}</p>
        </div>
      </div>
      <div slot="footer">
        <el-button @click="visible = false">关闭</el-button>
        <el-button type="primary" :loading="saving" @click="saveProject">保存项目</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import {
  createProject,
  deleteProject,
  deleteSecret,
  deleteStorageState,
  getProject,
  listProjects,
  putSecret,
  putStorageState,
  updateProject
} from '@/api/ui'
import { canOperate as checkCanOperate } from '@/utils/permission'
import { isSecretName, readErrors } from '@/utils/uiCase'

const PROJECT_KEYS = [
  'name',
  'base_url',
  'browser',
  'viewport_width',
  'viewport_height',
  'login_path',
  'headless',
  'action_timeout_ms',
  'case_timeout_s'
]

function blankProject() {
  return {
    id: null,
    name: '',
    base_url: '',
    browser: 'chromium',
    viewport_width: 1440,
    viewport_height: 900,
    login_path: '',
    headless: true,
    action_timeout_ms: 30000,
    case_timeout_s: 180,
    has_storage_state: false,
    secret_names: []
  }
}

export default {
  name: 'UiProjects',
  data() {
    return {
      list: [],
      total: 0,
      listLoading: false,
      query: { page: 1, size: 10 },
      visible: false,
      saving: false,
      storageLoading: false,
      form: blankProject(),
      saved: null,
      errors: [],
      storageText: '',
      secretDrafts: {},
      newSecret: { name: '', value: '' }
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    }
  },
  created() {
    this.fetchList()
  },
  methods: {
    fetchList() {
      this.listLoading = true
      listProjects(this.query).then(res => {
        this.list = res.data || []
        this.total = res.totalAccount || 0
        this.listLoading = false
      }).catch(() => {
        this.listLoading = false
      })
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
    fieldError(path) {
      const hit = this.errors.find(item => item.path === path)
      return hit ? hit.message : ''
    },
    openCreate() {
      this.form = blankProject()
      this.saved = null
      this.errors = []
      this.storageText = ''
      this.secretDrafts = {}
      this.newSecret = { name: '', value: '' }
      this.visible = true
    },
    openEdit(row) {
      getProject(row.id).then(res => {
        this.applyProject(res.data || {})
        this.visible = true
      })
    },
    applyProject(data) {
      const next = blankProject()
      PROJECT_KEYS.forEach(key => {
        if (data[key] != null) {
          next[key] = data[key]
        }
      })
      next.id = data.id
      next.has_storage_state = !!data.has_storage_state
      next.secret_names = data.secret_names || []
      const drafts = {}
      next.secret_names.forEach(name => {
        drafts[name] = ''
      })
      this.form = next
      this.saved = Object.assign({}, next)
      this.errors = []
      this.storageText = ''
      this.secretDrafts = drafts
      this.newSecret = { name: '', value: '' }
    },
    resetDialog() {
      this.errors = []
    },
    projectBody() {
      return {
        name: (this.form.name || '').trim(),
        base_url: (this.form.base_url || '').trim(),
        browser: 'chromium',
        viewport_width: this.form.viewport_width,
        viewport_height: this.form.viewport_height,
        login_path: this.form.login_path || '',
        headless: !!this.form.headless,
        action_timeout_ms: this.form.action_timeout_ms,
        case_timeout_s: this.form.case_timeout_s
      }
    },
    changedBody() {
      const body = this.projectBody()
      if (!this.saved) {
        return body
      }
      const diff = {}
      PROJECT_KEYS.forEach(key => {
        if (body[key] !== this.saved[key]) {
          diff[key] = body[key]
        }
      })
      return diff
    },
    saveProject() {
      const creating = !this.form.id
      const body = creating ? this.projectBody() : this.changedBody()
      if (!creating && !Object.keys(body).length) {
        this.$message.success('没有需要保存的修改')
        return
      }
      this.saving = true
      const request = creating ? createProject(body) : updateProject(this.form.id, body)
      request.then(res => {
        this.$message.success('项目已保存')
        this.applyProject(res.data || {})
        this.saving = false
        this.fetchList()
      }).catch(error => {
        this.errors = readErrors(error)
        this.saving = false
      })
    },
    handleDelete(row) {
      this.$confirm('确认删除项目 ' + row.name + '？项目下还有用例时无法删除。', '提示', { type: 'warning' }).then(() => {
        return deleteProject(row.id)
      }).then(() => {
        this.$message.success('已删除')
        this.fetchList()
      }).catch(() => {})
    },
    saveSecret(name, value) {
      if (!isSecretName(name)) {
        this.$message.warning('密钥名只允许字母、数字和下划线，且不能以数字开头')
        return
      }
      putSecret(this.form.id, name, value == null ? '' : String(value)).then(() => {
        this.$message.success('密钥已保存')
        return getProject(this.form.id)
      }).then(res => {
        if (res) {
          this.applyProject(res.data || {})
          this.fetchList()
        }
      }).catch(() => {})
    },
    addSecret() {
      this.saveSecret(this.newSecret.name.trim(), this.newSecret.value == null ? '' : String(this.newSecret.value))
    },
    removeSecret(name) {
      this.$confirm('确认删除密钥 ' + name + '？', '提示', { type: 'warning' }).then(() => {
        return deleteSecret(this.form.id, name)
      }).then(() => {
        this.$message.success('已删除密钥')
        return getProject(this.form.id)
      }).then(res => {
        if (res) {
          this.applyProject(res.data || {})
          this.fetchList()
        }
      }).catch(() => {})
    },
    saveStorage() {
      const raw = (this.storageText || '').trim()
      if (!raw) {
        this.$message.warning('请粘贴 JSON')
        return
      }
      let parsed
      try {
        parsed = JSON.parse(raw)
      } catch (e) {
        this.$message.warning('登录态不是合法 JSON')
        return
      }
      if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
        this.$message.warning('登录态必须是 JSON 对象')
        return
      }
      this.storageLoading = true
      putStorageState(this.form.id, parsed).then(res => {
        this.$message.success('登录态已保存')
        this.storageText = ''
        this.applyProject(res.data || {})
        this.storageLoading = false
        this.fetchList()
      }).catch(() => {
        this.storageLoading = false
      })
    },
    clearStorage() {
      this.$confirm('确认清除登录态？', '提示', { type: 'warning' }).then(() => {
        return deleteStorageState(this.form.id)
      }).then(() => {
        this.$message.success('已清除登录态')
        return getProject(this.form.id)
      }).then(res => {
        if (res) {
          this.applyProject(res.data || {})
          this.fetchList()
        }
      }).catch(() => {})
    }
  }
}
</script>

<style scoped>
.filter-bar {
  margin-bottom: 16px;
}
.project-grid {
  display: flex;
  align-items: flex-start;
}
.project-grid > div {
  flex: 1;
  min-width: 0;
}
.project-grid > div + div {
  margin-left: 24px;
}
.section-title {
  margin: 0 0 8px;
  font-weight: 600;
  color: #303133;
}
.hint,
.muted,
.job-note {
  color: #909399;
  font-size: 12px;
}
.block-hint {
  display: block;
  margin: 6px 0 0;
  line-height: 1.5;
}
.secret-row {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}
.secret-row .el-input {
  margin-right: 8px;
}
.secret-name {
  flex: none;
  width: 90px;
  margin-right: 8px;
  word-break: break-all;
}
.secret-ops {
  margin-top: 8px;
}
.job-note {
  margin: 0 0 8px;
  line-height: 1.6;
}
</style>
