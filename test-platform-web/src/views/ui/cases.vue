<template>
  <div class="app-container">
    <el-alert v-if="latestFailure" :closable="false" type="error" show-icon class="fail-banner">
      <template slot="title">
        最近失败：{{ latestFailure.name }}
        <el-button type="text" @click="openRun(latestFailure)">查看报告</el-button>
      </template>
    </el-alert>

    <div class="filter-bar">
      <el-select v-model="query.project_id" clearable placeholder="项目" style="width: 180px;" @change="handleSearch">
        <el-option v-for="item in projects" :key="item.id" :label="item.name" :value="item.id" />
      </el-select>
      <el-input v-model="query.group" clearable placeholder="分组" style="width: 180px;" @keyup.enter.native="handleSearch" />
      <el-button type="primary" icon="el-icon-search" @click="handleSearch">查询</el-button>
      <el-button v-if="canOperate" type="primary" icon="el-icon-plus" @click="openCreate">新建用例</el-button>
    </div>

    <el-table v-loading="listLoading" :data="list" border fit>
      <el-table-column prop="name" label="名称" min-width="160" show-overflow-tooltip />
      <el-table-column prop="group" label="分组" width="120" show-overflow-tooltip />
      <el-table-column prop="project_name" label="项目" width="140" show-overflow-tooltip />
      <el-table-column label="步骤" min-width="220" show-overflow-tooltip>
        <template slot-scope="{ row }">{{ stepPreview(row) || '—' }}</template>
      </el-table-column>
      <el-table-column label="状态" width="110">
        <template slot-scope="{ row }">
          <el-tag :type="statusTag(row.status)" size="mini">{{ statusLabel(row.status) }}</el-tag>
        </template>
      </el-table-column>
      <el-table-column label="耗时" width="90">
        <template slot-scope="{ row }">{{ formatDuration(row.duration_ms) }}</template>
      </el-table-column>
      <el-table-column label="操作" :width="canOperate ? 240 : 80" fixed="right">
        <template slot-scope="{ row }">
          <el-button v-if="canOperate" type="text" @click="openEdit(row)">编辑</el-button>
          <el-button type="text" :disabled="!row.last_run_id" @click="openRun(row)">报告</el-button>
          <el-button v-if="canOperate" type="text" :disabled="row.status === 'running'" @click="handleRun(row)">调试</el-button>
          <el-button v-if="canOperate && row.status === 'running'" type="text" @click="handleStop(row)">停止</el-button>
          <el-button v-if="canOperate" type="text" style="color: #F56C6C;" :disabled="row.status === 'running'" @click="handleDelete(row)">删除</el-button>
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
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { deleteCase, listAllProjects, listCases, runCase, stopRun } from '@/api/ui'
import { canOperate as checkCanOperate } from '@/utils/permission'
import { formatDuration, statusLabel, statusTag, stepPreview } from '@/utils/uiCase'

export default {
  name: 'UiCases',
  data() {
    return {
      list: [],
      total: 0,
      listLoading: false,
      projects: [],
      query: {
        project_id: '',
        group: '',
        page: 1,
        size: 10
      },
      timer: null
    }
  },
  computed: {
    ...mapGetters(['roles']),
    canOperate() {
      return checkCanOperate(this.roles)
    },
    latestFailure() {
      return this.list.find(row => row.status === 'failed' && row.last_run_id) || null
    }
  },
  created() {
    listAllProjects().then(rows => {
      this.projects = rows
    }).catch(() => {})
    this.fetchList()
  },
  beforeDestroy() {
    this.clearTimer()
  },
  methods: {
    formatDuration,
    statusLabel,
    statusTag,
    stepPreview,
    fetchList(quiet) {
      if (!quiet) {
        this.listLoading = true
      }
      const params = {
        page: this.query.page,
        size: this.query.size
      }
      if (this.query.group) {
        params.group = this.query.group
      }
      if (this.query.project_id) {
        params.project_id = this.query.project_id
      }
      listCases(params).then(res => {
        this.list = res.data || []
        this.total = res.totalAccount || 0
        this.listLoading = false
        this.watchRunning()
      }).catch(() => {
        this.listLoading = false
      })
    },
    watchRunning() {
      const running = this.list.some(item => item.status === 'running')
      if (running && !this.timer) {
        this.timer = setInterval(() => {
          this.fetchList(true)
        }, 2000)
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
    openCreate() {
      this.$router.push('/ui/cases/new')
    },
    openEdit(row) {
      this.$router.push('/ui/cases/' + row.id)
    },
    openRun(row) {
      this.$router.push('/ui/runs/' + row.last_run_id)
    },
    handleRun(row) {
      runCase(row.id).then(res => {
        const runId = res.data && res.data.run_id
        if (runId) {
          this.$router.push('/ui/runs/' + runId)
        }
      })
    },
    handleStop(row) {
      if (!row.last_run_id) {
        return
      }
      stopRun(row.last_run_id).then(() => {
        this.$message.success('已停止')
        this.fetchList()
      })
    },
    handleDelete(row) {
      this.$confirm('确认删除用例 ' + row.name + '？', '提示', { type: 'warning' }).then(() => {
        return deleteCase(row.id)
      }).then(() => {
        this.$message.success('已删除')
        this.fetchList()
      }).catch(() => {})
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
.fail-banner {
  margin-bottom: 16px;
}
</style>
