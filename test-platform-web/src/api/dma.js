import request from '@/utils/request'

const url = '/api/dma/cases'
export const listCases = () => request({ url, silent: true })
export const saveCase = (id, data) => request({
  url: id ? url + '/' + id : url, method: id ? 'put' : 'post', data, silent: true
})
export const deleteCase = id => request({ url: url + '/' + id, method: 'delete' })
