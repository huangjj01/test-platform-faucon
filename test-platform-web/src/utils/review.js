const PENDING_KEY = 'tp_pending_api_draft'

export function stashApiDraft(draft) {
  sessionStorage.setItem(PENDING_KEY, JSON.stringify(draft))
}

export function takeApiDraft() {
  const raw = sessionStorage.getItem(PENDING_KEY)
  if (!raw) {
    return null
  }
  sessionStorage.removeItem(PENDING_KEY)
  try {
    return JSON.parse(raw)
  } catch (e) {
    return null
  }
}

export function generationErrorText(error) {
  if (error && (error.code === 'ECONNABORTED' || /timeout/i.test(error.message || ''))) {
    return '生成超时，请重试'
  }
  const data = error && error.response && error.response.data
  const status = error && error.response && error.response.status
  const message = (data && (data.message || data.msg)) || ''
  if (message === 'Case draft generation is disabled.') {
    return '未开启生成'
  }
  if (message === 'Case draft generation is unavailable.') {
    return '生成暂不可用'
  }
  if (status === 429 || message === 'Case draft rate limit exceeded.') {
    return '本小时生成次数已用完'
  }
  if (status === 502 || message === 'Case draft model request failed.') {
    const detail = data && data.detail
    return detail ? '生成失败（' + detail + '）' : '生成失败'
  }
  return message || '生成失败'
}

export function reviewErrorText(item) {
  const row = item || {}
  const which = row.case == null ? '' : '第 ' + (Number(row.case) + 1) + ' 条 '
  return which + (row.path ? row.path + ' ' : '') + (row.message || '')
}

export function reviewStatusLabel(status) {
  if (status === 'draft') return '草稿'
  if (status === 'accepted') return '已通过'
  if (status === 'rejected') return '已驳回'
  return status || ''
}

export function reviewStatusTag(status) {
  if (status === 'accepted') return 'success'
  if (status === 'rejected') return 'danger'
  return 'info'
}
