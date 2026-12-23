import axios from 'axios'
import request from '@/utils/request'
import { getBackendOrigin } from '@/utils/backend'

export function getMockApiInfo(params) {
  return request({
    url: '/api/mock/getMockApiInfo',
    method: 'get',
    params
  })
}

export function addMockApiInfo(data) {
  return request({
    url: '/api/mock/mockApiInfo/add',
    method: 'post',
    data
  })
}

export function delMockApiInfo(data) {
  return request({
    url: '/api/mock/mockApiInfo/del',
    method: 'post',
    data
  })
}

export function tryMockPath(path) {
  return axios.get(getBackendOrigin() + path, {
    timeout: 20000,
    withCredentials: true,
    validateStatus: () => true
  })
}
