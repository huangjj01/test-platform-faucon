<template>
  <section class="app-main">
    <transition name="fade-transform" mode="out-in">
      <router-view :key="key" />
    </transition>
    <div v-if="infraMode" class="app-footer">infra: {{ infraMode }}</div>
  </section>
</template>

<script>
import { getHealth } from '@/api/user'

export default {
  name: 'AppMain',
  data() {
    return {
      infraMode: ''
    }
  },
  computed: {
    key() {
      return this.$route.path
    }
  },
  created() {
    getHealth().then(res => {
      this.infraMode = res.infra_mode || ''
    }).catch(() => {})
  }
}
</script>

<style scoped>
.app-main {
  /*50 = navbar  */
  min-height: calc(100vh - 50px);
  width: 100%;
  position: relative;
  overflow: hidden;
}
.app-footer {
  position: absolute;
  right: 16px;
  bottom: 8px;
  color: #909399;
  font-size: 12px;
}
.fixed-header+.app-main {
  padding-top: 50px;
}
</style>

<style lang="scss">
// fix css style bug in open el-dialog
.el-popup-parent--hidden {
  .fixed-header {
    padding-right: 15px;
  }
}
</style>
