<template>
  <div class="app-container">
    <div class="filter-bar">
      <el-input v-model="query.path" clearable placeholder="按 path 精确查询" style="width: 260px;" @keyup.enter.native="handleSearch" />
      <el-button type="primary" icon="el-icon-search" @click="handleSearch">查询</el-button>
      <el-button v-if="canOperate" type="primary" icon="el-icon-plus" @click="openEdit()">新建 Mock</el-button>
    </div>

    <el-table v-loading="listLoading" :data="list" border fit>
      <el-table-column prop="path" label="Path" min-width="180" show-overflow-tooltip />
      <el-table-column prop="status" label="HTTP 状态码" width="120" />
      <el-table-column prop="delay" label="延迟(ms)" width="110" />
      <el-table-column label="Response" min-width="220">
        <template slot-scope="{ row }">
          <el-popover placement="top" width="420" trigger="click">
            <pre class="json-pre">{{ formatJson(row.response) }}</pre>
            <el-button slot="reference" type="text">查看</el-button>
          </el-popover>
        </template>
      </el-table-column>
      <el-table-column prop="updated_time" label="更新时间" width="180" show-overflow-tooltip />
      <el-table-column label="操作" width="220" fixed="right">
        <template slot-scope="{ row }">
          <el-button type="text" @click="handleTry(row)">试请求</el-button>
          <el-button v-if="canOperate" type="text" @click="openEdit(row)">编辑</el-button>
          <el-button v-if="canOperate" type="text" style="color: #F56C6C;" @click="handleDelete(row)">删除</el-button>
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

    <el-dialog :title="isEdit ? '编辑 Mock' : '新建 Mock'" :visible.sync="editVisible" width="640px">
      <el-form ref="editForm" :model="editForm" :rules="editRules" label-width="120px">
        <el-form-item label="Path" prop="path">
          <el-input v-model="editForm.path" :disabled="isEdit" placeholder="/demo/ping" />
        </el-form-item>
        <el-form-item label="HTTP 状态码">
          <el-input-number v-model="editForm.status" :min="100" :max="599" />
        </el-form-item>
        <el-form-item label="延迟(ms)">
          <el-input-number v-model="editForm.delay" :min="0" />
        </el-form-item>
        <el-form-item label="Response" prop="response">
          <el-input v-model="editForm.response" type="textarea" :rows="8" placeholder="JSON 响应内容" />
        </el-form-item>
      </el-form>
      <div slot="footer">
        <el-button @click="editVisible = false">取消</el-button>
        <el-button type="primary" :loading="submitLoading" @click="submitEdit">保存</el-button>
      </div>
    </el-dialog>

    <el-dialog title="试请求结果" :visible.sync="tryVisible" width="640px">
      <p>HTTP {{ tryResult.status }}</p>
      <pre class="json-pre">{{ tryResult.body }}</pre>
    </el-dialog>
  </div>
</template>

<script>
import { mapGetters } from 'vuex'
import { addMockApiInfo, delMockApiInfo, getMockApiInfo, tryMockPath } from '@/api/mock'
import { canOperate as checkCanOperate, parseJsonOrRaw, parseMaybeJson } from '@/utils/permission'

export default {
  name: 'MockPlatform',
  data() {
    return {
      list: [],
      total: 0,
      listLoading: false,
      submitLoading: false,
      query: {
        path: '',
        page: 1,
        size: 10
      },
      editVisible: false,
      isEdit: false,
      editForm: {
        path: '',
        status: 200,
        delay: 0,
        response: '{\n  "ok": true\n}'
      },
      editRules: {
        path: [{ required: true, message: '请输入绝对路径', trigger: 'blur' }],
        response: [{ required: true, message: '请输入 response', trigger: 'blur' }]
      },
      tryVisible: false,
      tryResult: {
        status: '',
        body: ''
      }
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
    formatJson(value) {
      return parseMaybeJson(value)
    },
    fetchList() {
      this.listLoading = true
      const params = {
        page: this.query.page,
        size: this.query.size
      }
      if (this.query.path) {
        params.path = this.query.path
      }
      getMockApiInfo(params).then(res => {
        const data = res.data || {}
        this.list = data.list || []
        this.total = data.totalAccount || this.list.length
        this.listLoading = false
      }).catch(() => {
        this.listLoading = false
      })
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
      this.isEdit = !!row
      if (row) {
        this.editForm = {
          path: row.path,
          status: row.status || 200,
          delay: row.delay == null ? 0 : row.delay,
          response: this.formatJson(row.response) || ''
        }
      } else {
        this.editForm = {
          path: '',
          status: 200,
          delay: 0,
          response: '{\n  "ok": true\n}'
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
        this.submitLoading = true
        addMockApiInfo({
          path: this.editForm.path,
          status: this.editForm.status,
          delay: this.editForm.delay,
          response: parseJsonOrRaw(this.editForm.response)
        }).then(() => {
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
      this.$confirm(`确认删除 ${row.path}？`, '提示', { type: 'warning' }).then(() => {
        return delMockApiInfo({ path: row.path })
      }).then(() => {
        this.$message.success('已删除')
        this.fetchList()
      }).catch(() => {})
    },
    handleTry(row) {
      tryMockPath(row.path).then(res => {
        this.tryResult = {
          status: res.status,
          body: parseMaybeJson(res.data)
        }
        this.tryVisible = true
      }).catch(err => {
        this.$message.error(err.message || '试请求失败')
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
.json-pre {
  margin: 0;
  max-height: 360px;
  overflow: auto;
  white-space: pre-wrap;
  word-break: break-all;
}
</style>
