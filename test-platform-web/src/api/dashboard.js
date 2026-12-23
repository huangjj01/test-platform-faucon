import request from '@/utils/request'

export function getDashboardOverview(params) {
  return request({
    url: '/api/dashboard/overview',
    method: 'get',
    params
  })
}
