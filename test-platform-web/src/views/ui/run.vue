<template>
  <div v-loading="loading" class="app-container">
    <div class="filter-bar">
      <el-button icon="el-icon-back" @click="$router.push('/ui/cases')">返回列表</el-button>
      <el-button v-if="canOperate && run && run.status === 'running'" type="warning" :loading="stopping" @click="handleStop">停止</el-button>
    </div>

    <el-alert v-if="missing" :closable="false" type="warning" title="没有这条报告" show-icon />

    <template v-else-if="run">
      <div class="run-head">
        <div>
          <div class="run-title">{{ run.case_name || '执行报告' }}</div>
          <div class="muted">{{ runHeadline(run) }}<span v-if="summary.duration_ms != null"> · {{ formatDuration(summary.duration_ms) }}</span></div>
        </div>
        <el-tag :type="headlineTag" size="medium">{{ runHeadline(run) }}</el-tag>
      </div>

      <el-alert
        v-if="summary.error"
        :closable="false"
        :type="run.conclusion === 'env_failed' || run.status === 'failed' ? 'error' : 'info'"
        :title="summary.error"
        show-icon
        class="error-banner"
      />

      <div v-if="steps.length">
        <div v-for="step in steps" :key="step.seq" :class="['run-step', 'is-' + step.status]">
          <div class="run-step-head">
            <span>{{ step.seq }} {{ step.name || actionLabel(step.action) }}</span>
            <el-tag :type="stepTag(step.status)" size="mini">{{ stepStatusLabel(step.status) }}</el-tag>
            <el-tag v-if="step.flaky" type="warning" size="mini">不稳定</el-tag>
            <span class="muted">{{ formatDuration(step.duration_ms) }}</span>
          </div>
          <p v-if="step.error" class="step-error">{{ step.error }}</p>
          <div v-if="step.expected || step.actual" class="compare">
            <div>
              <div class="compare-label">期望</div>
              <pre>{{ step.expected }}</pre>
            </div>
            <div>
              <div class="compare-label">实际</div>
              <pre>{{ step.actual }}</pre>
            </div>
          </div>
          <p v-if="extractText(step)" class="muted">提取 {{ extractText(step) }}</p>
          <img v-if="shotUrl(step)" :src="shotUrl(step)" alt="" class="shot">
        </div>
      </div>

      <p v-if="traceUrl" class="trace">
        <a :href="traceUrl" target="_blank" rel="noopener">用 Playwright Trace Viewer 打开</a>
      </p>
    </template>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { getRun, stopRun, uiRunFileUrl } from '@/api/ui'
import { canOperate as checkCanOperate } from '@/utils/permission'
import { actionLabel, formatDuration, runHeadline, stepStatusLabel } from '@/utils/uiCase'

export default {
  name: 'UiRun',
  data() {
    return {
      loading: false,
      stopping: false,
      missing: false,
      run: null,
      timer: null
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    summary() {
      const summary = this.run && this.run.summary
      if (!summary || typeof summary !== 'object') {
        return {}
      }
      return summary
    },
    steps() {
      return this.summary.steps || []
    },
    headlineTag() {
      if (!this.run) {
        return 'info'
      }
      if (this.run.status === 'running') {
        return 'warning'
      }
      if (this.run.status === 'stopped') {
        return 'info'
      }
      if (this.run.conclusion === 'passed') {
        return 'success'
      }
      if (this.run.conclusion === 'failed' || this.run.conclusion === 'env_failed') {
        return 'danger'
      }
      return 'info'
    },
    traceUrl() {
      if (!this.run || (this.run.files || []).indexOf('trace.zip') === -1) {
        return ''
      }
      return uiRunFileUrl(this.run.id, 'trace.zip')
    }
  },
  created() {
    this.fetchRun(true)
  },
  beforeDestroy() {
    this.clearTimer()
  },
  methods: {
    actionLabel,
    formatDuration,
    runHeadline,
    stepStatusLabel,
    fetchRun(first) {
      if (first) {
        this.loading = true
      }
      getRun(this.$route.params.id).then(res => {
        this.run = res.data || null
        this.missing = !this.run
        this.loading = false
        if (this.run && this.run.status === 'running') {
          this.ensureTimer()
        } else {
          this.clearTimer()
        }
      }).catch(() => {
        this.missing = true
        this.loading = false
        this.clearTimer()
      })
    },
    ensureTimer() {
      if (this.timer) {
        return
      }
      this.timer = setInterval(() => {
        this.fetchRun(false)
      }, 1500)
    },
    clearTimer() {
      if (this.timer) {
        clearInterval(this.timer)
        this.timer = null
      }
    },
    stepTag(status) {
      if (status === 'passed') return 'success'
      if (status === 'failed') return 'danger'
      return 'info'
    },
    shotUrl(step) {
      const shot = step && step.screenshot
      if (!shot || !this.run || (this.run.files || []).indexOf(shot) === -1) {
        return ''
      }
      return uiRunFileUrl(this.run.id, shot)
    },
    extractText(step) {
      const extracts = step && step.extracts
      if (!extracts || typeof extracts !== 'object') {
        return ''
      }
      return Object.keys(extracts).map(key => key + '=' + extracts[key]).join('，')
    },
    handleStop() {
      this.stopping = true
      stopRun(this.run.id).then(() => {
        this.stopping = false
        this.fetchRun(false)
      }).catch(() => {
        this.stopping = false
      })
    }
  }
}
</script>

<style scoped>
.filter-bar {
  margin-bottom: 16px;
}
.run-head {
  display: flex;
  align-items: center;
  justify-content: space-between;
  margin-bottom: 16px;
}
.run-title {
  font-size: 18px;
  font-weight: 600;
  margin-bottom: 4px;
}
.muted {
  color: #909399;
  font-size: 13px;
}
.error-banner {
  margin-bottom: 16px;
}
.run-step {
  margin-bottom: 12px;
  padding: 12px;
  border: 1px solid #ebeef5;
  background: #fff;
}
.run-step.is-skipped {
  color: #c0c4cc;
  background: #fafafa;
}
.run-step.is-failed {
  border-color: #fbc4c4;
}
.run-step-head {
  display: flex;
  align-items: center;
}
.run-step-head > * {
  margin-right: 8px;
}
.step-error {
  margin: 8px 0 0;
  color: #f56c6c;
}
.compare {
  display: flex;
  margin-top: 8px;
}
.compare > div {
  flex: 1;
  min-width: 0;
  margin-right: 12px;
}
.compare pre {
  margin: 0;
  white-space: pre-wrap;
  word-break: break-word;
  font-family: Menlo, Monaco, Consolas, monospace;
  font-size: 12px;
}
.compare-label {
  margin-bottom: 4px;
  color: #909399;
  font-size: 12px;
}
.shot {
  display: block;
  max-width: 100%;
  margin-top: 8px;
  border: 1px solid #ebeef5;
}
.trace {
  margin-top: 8px;
}
</style>
