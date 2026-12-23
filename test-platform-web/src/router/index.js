import Vue from 'vue'
import Router from 'vue-router'

Vue.use(Router)

/* Layout */
import Layout from '@/layout'

/**
 * constantRoutes
 * a base page that does not have permission requirements
 * all roles can be accessed
 */
export const constantRoutes = [
  {
    path: '/login',
    component: () => import('@/views/login/index'),
    hidden: true
  },
  {
    path: '/404',
    component: () => import('@/views/404'),
    hidden: true
  },
  {
    path: '/dashboard',
    component: Layout,
    children: [{
      path: '',
      name: 'Dashboard',
      component: () => import('@/views/dashboard/index'),
      meta: { title: '仪表台', icon: 'el-icon-data-analysis' }
    }]
  },
  {
    path: '/',
    component: Layout,
    redirect: '/automation',
    children: [{
      path: 'automation/review',
      name: 'AutomationReview',
      hidden: true,
      component: () => import('@/views/automation/review'),
      meta: { title: '评审用例', activeMenu: '/automation' }
    }, {
      path: 'automation',
      name: 'Automation',
      component: () => import('@/views/automation/index'),
      meta: { title: '接口自动化', icon: 'el-icon-s-operation' }
    }]
  },
  {
    path: '/dma',
    component: Layout,
    redirect: '/dma/cases',
    alwaysShow: true,
    meta: { title: 'DMA 自动化', icon: 'el-icon-data-line' },
    children: [{
      path: 'cases',
      name: 'DmaCases',
      component: () => import('@/views/dma/index'),
      meta: { title: '用例管理' }
    }, {
      path: 'runs',
      name: 'DmaRuns',
      component: () => import('@/views/dma/runs'),
      meta: { title: '执行记录' }
    }, {
      path: 'fix-parser',
      name: 'FixParser',
      component: () => import('@/views/fix-parser/index'),
      meta: { title: 'FIX 报文解析' }
    }]
  },
  {
    path: '/benchmark',
    component: Layout,
    redirect: '/benchmark/index',
    children: [{
      path: 'index',
      name: 'Benchmark',
      component: () => import('@/views/benchmark/index'),
      meta: { title: '性能测试', icon: 'el-icon-odometer' }
    }]
  },
  {
    path: '/mock',
    component: Layout,
    children: [{
      path: 'index',
      name: 'MockPlatform',
      component: () => import('@/views/mock/index'),
      meta: { title: 'Mock 平台', icon: 'el-icon-connection' }
    }]
  },
  { path: '*', redirect: '/404', hidden: true }
]

const createRouter = () => new Router({
  scrollBehavior: () => ({ y: 0 }),
  routes: constantRoutes
})

const router = createRouter()

export function resetRouter() {
  const newRouter = createRouter()
  router.matcher = newRouter.matcher
}

export default router
