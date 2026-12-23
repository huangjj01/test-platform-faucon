<template>
  <el-radio-group
    :value="current"
    size="mini"
    class="backend-switch"
    :class="{ dark: dark }"
    @input="handleChange"
  >
    <el-radio-button
      v-for="item in targets"
      :key="item.id"
      :label="item.id"
    >
      {{ item.label }}
    </el-radio-button>
  </el-radio-group>
</template>

<script>
import { BACKEND_TARGETS } from '@/utils/backend'

export default {
  name: 'BackendSwitch',
  props: {
    dark: {
      type: Boolean,
      default: false
    }
  },
  data() {
    return {
      targets: BACKEND_TARGETS
    }
  },
  computed: {
    current() {
      return this.$store.state.backend.current
    }
  },
  methods: {
    async handleChange(id) {
      const changed = await this.$store.dispatch('backend/setTarget', id)
      if (!changed) {
        return
      }
      await this.$store.dispatch('user/resetToken')
      this.$message.success(`已切换到 ${this.$store.getters.backendLabel} 后端`)
      this.$nextTick(() => {
        location.reload()
      })
    }
  }
}
</script>

<style lang="scss" scoped>
.backend-switch {
  vertical-align: middle;

  &.dark ::v-deep .el-radio-button__inner {
    background: transparent;
    color: #d3dce6;
    border-color: rgba(255, 255, 255, 0.25);
  }

  &.dark ::v-deep .el-radio-button__orig-radio:checked + .el-radio-button__inner {
    background: #409EFF;
    border-color: #409EFF;
    color: #fff;
    box-shadow: none;
  }
}
</style>
