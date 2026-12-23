import request from '@/utils/request'

export function getBenchType() {
  return request({
    url: '/benchmark/getBenchType',
    method: 'get'
  })
}

export function getBizList() {
  return request({
    url: '/benchmark/getBizList',
    method: 'get'
  })
}

export function addBiz(biz_name) {
  return request({
    url: '/benchmark/addBiz',
    method: 'get',
    params: { biz_name }
  })
}

export function getBenchmarkHostList() {
  return request({
    url: '/benchmark/getBenchmarkHostList',
    method: 'get'
  })
}

export function getHostListGo() {
  return request({
    url: '/benchmark/getHostListGo',
    method: 'get'
  })
}

export function getLocustHost() {
  return request({
    url: '/benchmark/locustHost',
    method: 'get'
  })
}

export function addBenchmarkTesing(selectedOption, data) {
  return request({
    url: '/benchmark/addBenchmarkTesing',
    method: 'post',
    params: { selectedOption },
    data
  })
}

export function getBenchmarkTestings(params) {
  return request({
    url: '/benchmark/getBenchmarkTestings',
    method: 'get',
    params
  })
}

export function delTesting(name) {
  return request({
    url: '/benchmark/delTesting',
    method: 'get',
    params: { name }
  })
}

export function execTesting(name) {
  return request({
    url: '/benchmark/execTesting',
    method: 'get',
    params: { name }
  })
}

export function sendStop(name) {
  return request({
    url: '/benchmark/sendStop',
    method: 'get',
    params: { name }
  })
}

export function terminateTesting(name) {
  return request({
    url: '/benchmark/terminateTesting',
    method: 'get',
    params: { name }
  })
}

export function getResult(name) {
  return request({
    url: '/benchmark/getResult',
    method: 'get',
    params: { name }
  })
}

export function uploadFile(formData) {
  return request({
    url: '/benchmark/uploadFile',
    method: 'post',
    data: formData
  })
}

export function getBenchmarkBusinessCfg(params) {
  return request({
    url: '/benchmark/getBenchmarkBusinessCfg',
    method: 'get',
    params
  })
}

export function delBenchmarkBusinessCfg(file) {
  return request({
    url: '/benchmark/delBenchmarkBusinessCfg',
    method: 'get',
    params: { file }
  })
}
