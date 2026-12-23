<template>
  <div class="app-container">
    <div class="filter-bar">
      <el-button icon="el-icon-back" @click="$router.push('/automation')">返回用例</el-button>
      <el-radio-group v-model="status" @change="fetchList">
        <el-radio-button label="">全部</el-radio-button>
        <el-radio-button label="draft">草稿</el-radio-button>
        <el-radio-button label="accepted">已通过</el-radio-button>
        <el-radio-button label="rejected">已驳回</el-radio-button>
      </el-radio-group>
    </div>

    <div v-loading="loading">
      <p v-if="!list.length && !loading" class="muted">还没有评审用例</p>
      <div
        v-for="item in list"
        :id="'review-case-' + item.id"
        :key="item.id"
        :class="['review-card', { 'is-focus': isFocus(item.id) }]"
      >
        <div class="review-head">
          <span class="review-title">{{ item.title }}</span>
          <el-tag size="mini">{{ item.priority }}</el-tag>
          <el-tag size="mini" type="info">{{ skillName(item.skill) }}</el-tag>
          <el-tag size="mini" :type="reviewStatusTag(item.status)">{{ reviewStatusLabel(item.status) }}</el-tag>
          <span v-if="canOperate" class="review-ops">
            <el-button type="text" @click="openEdit(item)">编辑</el-button>
            <el-button v-if="item.status !== 'accepted'" type="text" @click="decide(item, 'accepted')">通过</el-button>
            <el-button v-if="item.status !== 'rejected'" type="text" @click="decide(item, 'rejected')">驳回</el-button>
            <el-button v-if="item.status === 'accepted'" type="text" @click="openAutomate(item)">生成自动化</el-button>
          </span>
        </div>
        <p class="precondition">前置条件：{{ item.precondition || '无' }}</p>
        <div v-for="(step, index) in item.steps" :key="item.id + '-' + index" class="review-step">
          <span class="seq">{{ index + 1 }}</span>
          <div>
            <div>{{ step.action }}</div>
            <div class="muted">期望 {{ step.expected }}</div>
          </div>
        </div>
        <el-collapse v-if="item.requirement">
          <el-collapse-item title="来源需求" name="requirement">
            <pre class="requirement">{{ item.requirement }}</pre>
          </el-collapse-item>
        </el-collapse>
      </div>
    </div>

    <el-dialog title="编辑评审用例" :visible.sync="editVisible" width="720px" top="4vh">
      <el-form label-width="90px">
        <el-form-item label="标题" required>
          <el-input v-model="editForm.title" maxlength="200" />
        </el-form-item>
        <el-form-item label="前置条件">
          <el-input v-model="editForm.precondition" type="textarea" :rows="2" maxlength="2000" />
        </el-form-item>
        <el-form-item label="优先级" required>
          <el-select v-model="editForm.priority">
            <el-option label="P0" value="P0" />
            <el-option label="P1" value="P1" />
            <el-option label="P2" value="P2" />
          </el-select>
        </el-form-item>
      </el-form>
      <div class="section-title">步骤</div>
      <div v-for="(step, index) in editForm.steps" :key="index" class="edit-step">
        <span class="seq">{{ index + 1 }}</span>
        <el-input v-model="step.action" maxlength="500" placeholder="操作" />
        <el-input v-model="step.expected" maxlength="500" placeholder="期望" />
        <el-button type="text" :disabled="index === 0" @click="moveStep(index, -1)">上移</el-button>
        <el-button type="text" :disabled="index === editForm.steps.length - 1" @click="moveStep(index, 1)">下移</el-button>
        <el-button type="text" style="color: #F56C6C;" :disabled="editForm.steps.length === 1" @click="editForm.steps.splice(index, 1)">删除</el-button>
      </div>
      <el-button type="text" icon="el-icon-plus" :disabled="editForm.steps.length >= 8" @click="editForm.steps.push({ action: '', expected: '' })">添加步骤</el-button>
      <p class="hint block-hint">保存后状态会退回草稿。已通过的用例要重新通过，才能再生成自动化。</p>
      <div slot="footer">
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="saving" @click="submitEdit">保存</el-button>
      </div>
    </el-dialog>

    <el-dialog title="生成自动化" :visible.sync="automateVisible" width="640px" :close-on-click-modal="false">
      <p v-if="automateCase">用例：{{ automateCase.title }}</p>
      <el-form label-width="90px">
        <el-form-item label="分组" required>
          <el-input v-model="automateForm.group" maxlength="100" />
        </el-form-item>
        <el-form-item label="Host" required>
          <el-input v-model="automateForm.host" maxlength="256" placeholder="http://trade.example" />
        </el-form-item>
        <el-form-item label="接口说明">
          <el-input v-model="automateForm.spec" type="textarea" :rows="4" maxlength="30000" placeholder="可空。有 OpenAPI 或路径说明就贴上" />
        </el-form-item>
      </el-form>
      <el-alert v-if="automateErrors.length" :closable="false" type="error" class="draft-errors">
        <div v-for="(item, index) in automateErrors" :key="index">{{ reviewErrorText(item) }}</div>
      </el-alert>
      <div slot="footer">
        <el-button @click="automateVisible = false">取消</el-button>
        <el-button type="primary" :loading="automateLoading" :disabled="automateLoading" @click="submitAutomate">生成</el-button>
      </div>
    </el-dialog>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { decideReviewCase, generateCaseDraft, listReviewCases, listReviewSkills, updateReviewCase } from '@/api/automation'
import { canOperate as checkCanOperate } from '@/utils/permission'
import { generationErrorText, reviewErrorText, reviewStatusLabel, reviewStatusTag, stashApiDraft } from '@/utils/review'

export default {
  name: 'AutomationReview',
  data() {
    return {
      status: '',
      list: [],
      skills: [],
      loading: false,
      saving: false,
      editVisible: false,
      editOriginStatus: '',
      editForm: {
        id: null,
        title: '',
        precondition: '',
        priority: 'P1',
        steps: []
      },
      automateVisible: false,
      automateLoading: false,
      automateCase: null,
      automateForm: {
        group: '',
        host: '',
        spec: ''
      },
      automateErrors: []
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    focusIds() {
      const raw = this.$route.query.focus || ''
      return String(raw).split(',').map(item => Number(item)).filter(item => item)
    }
  },
  created() {
    listReviewSkills().then(res => {
      this.skills = res.data || []
    }).catch(() => {})
    this.fetchList()
  },
  methods: {
    reviewErrorText,
    reviewStatusLabel,
    reviewStatusTag,
    skillName(id) {
      const found = this.skills.find(item => item.id === id)
      return found ? found.name : (id || '')
    },
    isFocus(id) {
      return this.focusIds.indexOf(Number(id)) !== -1
    },
    fetchList() {
      this.loading = true
      const params = {}
      if (this.status) {
        params.status = this.status
      }
      listReviewCases(params).then(res => {
        this.list = res.data || []
        this.loading = false
        this.$nextTick(() => this.scrollToFocus())
      }).catch(() => {
        this.loading = false
      })
    },
    scrollToFocus() {
      const id = this.focusIds[0]
      if (!id) {
        return
      }
      const node = document.getElementById('review-case-' + id)
      if (node && node.scrollIntoView) {
        node.scrollIntoView({ block: 'center' })
      }
    },
    openEdit(item) {
      this.editOriginStatus = item.status
      this.editForm = {
        id: item.id,
        title: item.title || '',
        precondition: item.precondition || '',
        priority: item.priority || 'P1',
        steps: (item.steps || []).map(step => ({
          action: step.action || '',
          expected: step.expected || ''
        }))
      }
      if (!this.editForm.steps.length) {
        this.editForm.steps.push({ action: '', expected: '' })
      }
      this.editVisible = true
    },
    moveStep(index, delta) {
      const target = index + delta
      const steps = this.editForm.steps
      if (target < 0 || target >= steps.length) {
        return
      }
      const current = steps[index]
      this.$set(steps, index, steps[target])
      this.$set(steps, target, current)
    },
    submitEdit() {
      const title = (this.editForm.title || '').trim()
      const precondition = this.editForm.precondition || ''
      const steps = (this.editForm.steps || []).map(step => ({
        action: (step.action || '').trim(),
        expected: (step.expected || '').trim()
      }))
      if (!title || title.length > 200) {
        this.$message.warning('标题需要 1～200 字')
        return
      }
      if (precondition.length > 2000) {
        this.$message.warning('前置条件最长 2000 字')
        return
      }
      if (['P0', 'P1', 'P2'].indexOf(this.editForm.priority) === -1) {
        this.$message.warning('优先级只能是 P0、P1、P2')
        return
      }
      if (!steps.length || steps.length > 8 || steps.some(step => !step.action || !step.expected)) {
        this.$message.warning('步骤 1～8 条，每步操作和期望都不能空')
        return
      }
      if (steps.some(step => step.action.length > 500 || step.expected.length > 500)) {
        this.$message.warning('每步操作和期望最长 500 字')
        return
      }
      this.saving = true
      updateReviewCase({
        id: this.editForm.id,
        title: title,
        precondition: precondition,
        priority: this.editForm.priority,
        steps: steps
      }).then(() => {
        this.saving = false
        this.editVisible = false
        this.$message.success(this.editOriginStatus === 'accepted' ? '已保存，需要重新通过后才能生成自动化' : '已保存')
        this.fetchList()
      }).catch(() => {
        this.saving = false
      })
    },
    decide(item, status) {
      decideReviewCase({ id: item.id, status: status }).then(() => {
        this.$message.success(status === 'accepted' ? '已通过' : '已驳回')
        this.fetchList()
      })
    },
    openAutomate(item) {
      this.automateCase = item
      this.automateForm = {
        group: this.$route.query.group || '',
        host: '',
        spec: ''
      }
      this.automateErrors = []
      this.automateVisible = true
    },
    submitAutomate() {
      const group = (this.automateForm.group || '').trim()
      const host = (this.automateForm.host || '').trim()
      const spec = this.automateForm.spec || ''
      if (!group || !host) {
        this.$message.warning('请填写分组和 host')
        return
      }
      if (!/^https?:\/\//.test(host)) {
        this.$message.warning('host 需要以 http:// 或 https:// 开头')
        return
      }
      this.automateLoading = true
      this.automateErrors = []
      generateCaseDraft({
        review_case_id: this.automateCase.id,
        group: group,
        host: host,
        spec: spec
      }).then(res => {
        const data = res.data || {}
        this.automateLoading = false
        if (!data.valid) {
          this.automateErrors = data.errors || []
          return
        }
        const draft = (data.cases || [])[0]
        if (!draft) {
          this.$message.warning('没有生成草稿')
          return
        }
        stashApiDraft(draft)
        this.automateVisible = false
        this.$router.push('/automation')
      }).catch(error => {
        this.automateLoading = false
        const status = error.response && error.response.status
        const data = error.response && error.response.data
        const message = (data && data.message) || ''
        if (status === 404) {
          this.list = this.list.filter(item => item.id !== this.automateCase.id)
          this.automateVisible = false
          this.$message.warning('用例不存在')
          return
        }
        if (status === 400 && message === 'Review case is not accepted.') {
          this.automateVisible = false
          this.$message.warning('这条用例已经不是通过状态')
          this.fetchList()
          return
        }
        this.$message.error(generationErrorText(error))
      })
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
.muted,
.hint {
  color: #909399;
  font-size: 12px;
}
.block-hint {
  display: block;
  margin: 6px 0 0;
}
.review-card {
  margin-bottom: 12px;
  padding: 12px 16px;
  border: 1px solid #ebeef5;
  background: #fff;
}
.review-card.is-focus {
  border-color: #409eff;
}
.review-head {
  display: flex;
  align-items: center;
  flex-wrap: wrap;
}
.review-head > * {
  margin-right: 8px;
}
.review-title {
  font-weight: 600;
}
.review-ops {
  margin-left: auto;
}
.precondition {
  margin: 8px 0;
  color: #606266;
}
.review-step {
  display: flex;
  margin-bottom: 8px;
}
.seq {
  flex: none;
  width: 24px;
  color: #909399;
}
.requirement {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: inherit;
}
.section-title {
  margin: 0 0 8px;
  font-weight: 600;
}
.edit-step {
  display: flex;
  align-items: center;
  margin-bottom: 8px;
}
.edit-step .el-input {
  margin-right: 8px;
}
.draft-errors {
  margin-top: 12px;
}
</style>
