import axios from 'axios'
import { Message } from 'element-ui'
import store from '@/store'
import { getToken } from '@/utils/auth'
import { getBackendOrigin } from '@/utils/backend'

const service = axios.create({
  baseURL: process.env.VUE_APP_BASE_API || '',
  withCredentials: true,
  timeout: 20000
})

function isSuccessCode(code) {
  return code === 200 || code === 0
}

function extractMessage(data, fallback) {
  if (!data || typeof data !== 'object') {
    return fallback
  }
  return data.message || data.msg || fallback
}

function handleUnauthorized() {
  if (!getToken()) {
    return
  }
  store.dispatch('user/resetToken').then(() => {
    location.reload()
  })
}

service.interceptors.request.use(
  config => {
    config.baseURL = getBackendOrigin()
    return config
  },
  error => Promise.reject(error)
)

service.interceptors.response.use(
  response => {
    const res = response.data
    if (res && typeof res === 'object' && Object.prototype.hasOwnProperty.call(res, 'code')) {
      if (res.code === 401) {
        handleUnauthorized()
        const msg = extractMessage(res, '请先登录')
        Message({ message: msg, type: 'error', duration: 5000 })
        return Promise.reject(new Error(msg))
      }
      if (isSuccessCode(res.code)) {
        return res
      }
      const msg = extractMessage(res, '请求失败')
      if (!response.config.silent) {
        Message({ message: msg, type: 'error', duration: 5000 })
      }
      return Promise.reject(new Error(msg))
    }
    return res
  },
  error => {
    const status = error.response && error.response.status
    const data = error.response && error.response.data
    if (status === 401) {
      handleUnauthorized()
    }
    const msg = extractMessage(data, error.message || '网络错误')
    if (!(error.config && error.config.silent)) {
      Message({ message: msg, type: 'error', duration: 5000 })
    }
    return Promise.reject(error)
  }
)

export default service
