import request from '@/utils/request'
import { getBackendOrigin } from '@/utils/backend'

export function listProjects(params) {
  return request({
    url: '/api/ui/projects',
    method: 'get',
    params
  })
}

export function getProject(id) {
  return request({
    url: '/api/ui/projects/' + id,
    method: 'get'
  })
}

export function createProject(data) {
  return request({
    url: '/api/ui/projects',
    method: 'post',
    data
  })
}

export function updateProject(id, data) {
  return request({
    url: '/api/ui/projects/' + id,
    method: 'patch',
    data
  })
}

export function deleteProject(id) {
  return request({
    url: '/api/ui/projects/' + id,
    method: 'delete'
  })
}

export function putSecret(id, name, value) {
  return request({
    url: '/api/ui/projects/' + id + '/secrets/' + encodeURIComponent(name),
    method: 'put',
    data: { value: value }
  })
}

export function deleteSecret(id, name) {
  return request({
    url: '/api/ui/projects/' + id + '/secrets/' + encodeURIComponent(name),
    method: 'delete'
  })
}

export function putStorageState(id, data) {
  return request({
    url: '/api/ui/projects/' + id + '/storageState',
    method: 'put',
    data
  })
}

export function deleteStorageState(id) {
  return request({
    url: '/api/ui/projects/' + id + '/storageState',
    method: 'delete'
  })
}

export function listCases(params) {
  return request({
    url: '/api/ui/cases',
    method: 'get',
    params
  })
}

export function getCase(id) {
  return request({
    url: '/api/ui/cases/' + id,
    method: 'get'
  })
}

export function createCase(data) {
  return request({
    url: '/api/ui/cases',
    method: 'post',
    data
  })
}

export function updateCase(id, data) {
  return request({
    url: '/api/ui/cases/' + id,
    method: 'put',
    data
  })
}

export function deleteCase(id) {
  return request({
    url: '/api/ui/cases/' + id,
    method: 'delete'
  })
}

export function validateCase(data) {
  return request({
    url: '/api/ui/validateCase',
    method: 'post',
    data
  })
}

export function runCase(id) {
  return request({
    url: '/api/ui/cases/' + id + '/run',
    method: 'post'
  })
}

export function getRun(id) {
  return request({
    url: '/api/ui/runs/' + id,
    method: 'get'
  })
}

export function stopRun(id) {
  return request({
    url: '/api/ui/runs/' + id + '/stop',
    method: 'post'
  })
}

export function listAllProjects() {
  const size = 20
  function load(page, collected) {
    return listProjects({ page: page, size: size }).then(res => {
      const rows = collected.concat(res.data || [])
      const total = res.totalAccount || rows.length
      if ((res.data || []).length && rows.length < total) {
        return load(page + 1, rows)
      }
      return rows
    })
  }
  return load(1, [])
}

export function uiRunFileUrl(runId, relativePath) {
  const encoded = String(relativePath || '').split('/').map(part => encodeURIComponent(part)).join('/')
  return getBackendOrigin() + '/api/ui/runs/' + runId + '/files/' + encoded
}
