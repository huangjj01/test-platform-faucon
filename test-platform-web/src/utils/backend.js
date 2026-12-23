const STORAGE_KEY = 'tp_backend'

export const BACKEND_TARGETS = [
  {
    id: 'python',
    label: 'FastAPI',
    port: Number(process.env.VUE_APP_PYTHON_PORT || 30083)
  }
]

export function getBackendTarget() {
  return BACKEND_TARGETS[0]
}

export function getStoredBackendId() {
  return BACKEND_TARGETS[0].id
}

export function persistBackendId() {
  try {
    window.localStorage.setItem(STORAGE_KEY, BACKEND_TARGETS[0].id)
  } catch (e) {
    // ignore quota / private mode
  }
  return BACKEND_TARGETS[0].id
}

export function getBackendOrigin() {
  const target = BACKEND_TARGETS[0]
  const { protocol, hostname } = window.location
  return `${protocol}//${hostname}:${target.port}`
}
