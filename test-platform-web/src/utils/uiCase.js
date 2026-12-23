let stepUid = 1

export const ACTION_OPTIONS = [
  { value: 'goto', label: '打开页面' },
  { value: 'click', label: '点击' },
  { value: 'fill', label: '输入' },
  { value: 'press', label: '按键' },
  { value: 'expect', label: '断言' },
  { value: 'http', label: '接口' },
  { value: 'screenshot', label: '截图' }
]

export const LOCATOR_OPTIONS = [
  { value: 'testid', label: 'data-testid' },
  { value: 'role', label: 'role' },
  { value: 'text', label: '可见文案' },
  { value: 'css', label: 'CSS' }
]

export const EXPECT_OPTIONS = [
  { value: 'url', label: '地址' },
  { value: 'text', label: '文案' },
  { value: 'visible', label: '元素可见' },
  { value: 'hidden', label: '元素不可见' }
]

export const HTTP_METHODS = ['GET', 'POST', 'PUT', 'PATCH', 'DELETE']

const STATUS_LABEL = {
  init: '未执行',
  running: '执行中',
  passed: '通过',
  failed: '失败',
  env_failed: '环境失败',
  stopped: '已停止'
}

const STEP_STATUS_LABEL = {
  passed: '通过',
  failed: '失败',
  skipped: '跳过'
}

export function statusLabel(status) {
  return STATUS_LABEL[status] || status || '—'
}

export function statusTag(status) {
  if (status === 'passed') return 'success'
  if (status === 'failed' || status === 'env_failed') return 'danger'
  if (status === 'running') return 'warning'
  return 'info'
}

export function stepStatusLabel(status) {
  return STEP_STATUS_LABEL[status] || status || '—'
}

export function actionLabel(action) {
  const found = ACTION_OPTIONS.find(item => item.value === action)
  return found ? found.label : (action || '步骤')
}

export function stepTitle(step, index) {
  if (step && step.name) {
    return step.name
  }
  return actionLabel(step && step.action) || ('步骤 ' + ((index || 0) + 1))
}

export function formatDuration(ms) {
  if (ms == null || ms === '') {
    return '—'
  }
  const num = Number(ms)
  if (Number.isNaN(num)) {
    return '—'
  }
  return (num / 1000).toFixed(1) + ' 秒'
}

export function stepPreview(row) {
  const names = row && row.step_names ? row.step_names : []
  const text = names.map(name => name || '').join(' → ')
  if (row && Number(row.step_count) > names.length && text) {
    return text + '…'
  }
  return text
}

export function runHeadline(run) {
  if (!run) {
    return ''
  }
  if (run.status === 'running') {
    return '执行中'
  }
  if (run.status === 'stopped') {
    return '已停止'
  }
  if (run.conclusion === 'passed') {
    return '通过'
  }
  if (run.conclusion === 'failed') {
    return '页面或接口断言失败'
  }
  if (run.conclusion === 'env_failed' || run.status === 'failed') {
    return '环境失败'
  }
  return ''
}

export function isSecretName(name) {
  return /^[A-Za-z_][A-Za-z0-9_]*$/.test(name || '')
}

export function readErrors(error) {
  const data = error && error.response && error.response.data
  const errors = data && data.data && data.data.errors
  return Array.isArray(errors) ? errors : []
}

export function emptyHttpAssertion(type) {
  return {
    type: type || 'status',
    expectStatus: 200,
    path: '',
    expectText: '*'
  }
}

export function emptyStep(overrides) {
  return Object.assign({
    uid: stepUid++,
    originSeq: null,
    name: '',
    action: 'goto',
    path: '/',
    locatorBy: 'testid',
    locatorValue: '',
    locatorRole: 'button',
    locatorName: '',
    value: '',
    key: 'Enter',
    expectKind: 'text',
    expectUrl: '',
    expectText: '',
    expectExact: true,
    screenshotName: '',
    httpMethod: 'GET',
    httpUrl: '',
    httpHeaders: '{}',
    httpQuery: '{}',
    httpBody: '',
    httpAssertions: [emptyHttpAssertion('status')],
    httpExtracts: []
  }, overrides || {})
}

export function emptyCaseForm() {
  return {
    id: null,
    name: '',
    group: '',
    project_id: null,
    browser: '',
    stop_on_fail: true,
    status: 'init',
    last_run_id: null,
    steps: [emptyStep()]
  }
}

function prettyJson(value, fallback) {
  if (value == null || value === '') {
    return fallback
  }
  if (typeof value === 'string') {
    return value
  }
  try {
    return JSON.stringify(value, null, 2)
  } catch (e) {
    return fallback
  }
}

function applyLocator(form, locator) {
  const source = locator || {}
  form.locatorBy = source.by || 'testid'
  form.locatorValue = source.value || ''
  form.locatorRole = source.role || 'button'
  form.locatorName = source.name || ''
}

export function stepFromApi(step) {
  const spec = (step && step.spec) || {}
  const form = emptyStep({
    originSeq: step && step.seq,
    name: (step && step.name) || '',
    action: (step && step.action) || 'goto',
    path: ''
  })
  if (form.action === 'goto') {
    form.path = spec.path || ''
  }
  if (form.action === 'click' || form.action === 'fill' || form.action === 'press') {
    applyLocator(form, spec.locator)
  }
  if (form.action === 'fill') {
    form.value = spec.value == null ? '' : String(spec.value)
  }
  if (form.action === 'press') {
    form.key = spec.key || ''
  }
  if (form.action === 'expect') {
    form.expectKind = spec.kind || 'text'
    form.expectUrl = spec.url || ''
    form.expectText = spec.text || ''
    form.expectExact = spec.exact !== false
    if (spec.kind === 'visible' || spec.kind === 'hidden') {
      applyLocator(form, spec.locator)
    }
  }
  if (form.action === 'screenshot') {
    form.screenshotName = spec.name || ''
  }
  if (form.action === 'http') {
    form.httpMethod = spec.method || 'GET'
    form.httpUrl = spec.url || ''
    form.httpHeaders = prettyJson(spec.headers, '{}')
    form.httpQuery = prettyJson(spec.query, '{}')
    form.httpBody = spec.body == null ? '' : prettyJson(spec.body, '')
    const assertions = (spec.assertions || []).map(item => ({
      type: item.type === 'json' ? 'json' : 'status',
      expectStatus: Number(item.expect) || 200,
      path: item.path || '',
      expectText: item.expect == null ? '' : String(item.expect)
    }))
    form.httpAssertions = assertions.length ? assertions : [emptyHttpAssertion('status')]
    form.httpExtracts = (spec.extracts || []).map(item => ({
      as: item.as || '',
      path: item.path || ''
    }))
  }
  return form
}

export function caseFromApi(data) {
  const form = emptyCaseForm()
  form.id = data.id
  form.name = data.name || ''
  form.group = data.group || ''
  form.project_id = data.project_id
  form.browser = data.browser || ''
  form.stop_on_fail = data.stop_on_fail !== false
  form.status = data.status || 'init'
  form.last_run_id = data.last_run_id || null
  const steps = (data.steps || []).map(stepFromApi)
  form.steps = steps.length ? steps : [emptyStep()]
  return form
}

function localError(path, message) {
  const error = new Error(message)
  error.path = path
  return error
}

function parseJsonObject(text, path) {
  const raw = String(text == null ? '' : text).trim()
  if (!raw) {
    return {}
  }
  let parsed
  try {
    parsed = JSON.parse(raw)
  } catch (e) {
    throw localError(path, '需要是 JSON 对象')
  }
  if (!parsed || typeof parsed !== 'object' || Array.isArray(parsed)) {
    throw localError(path, '需要是 JSON 对象')
  }
  return parsed
}

function parseBody(text, path) {
  const raw = String(text == null ? '' : text).trim()
  if (!raw) {
    return null
  }
  try {
    return JSON.parse(raw)
  } catch (e) {
    throw localError(path, 'Body 需要是 JSON')
  }
}

function locatorToApi(step) {
  if (step.locatorBy === 'role') {
    return {
      by: 'role',
      role: (step.locatorRole || '').trim(),
      name: step.locatorName == null ? '' : String(step.locatorName)
    }
  }
  return {
    by: step.locatorBy || 'testid',
    value: step.locatorValue == null ? '' : String(step.locatorValue)
  }
}

function stepToApi(step, index) {
  const prefix = 'steps[' + index + ']'
  const action = step.action
  let spec = {}
  if (action === 'goto') {
    spec = { path: (step.path || '').trim() }
  } else if (action === 'click') {
    spec = { locator: locatorToApi(step) }
  } else if (action === 'fill') {
    spec = {
      locator: locatorToApi(step),
      value: step.value == null ? '' : String(step.value)
    }
  } else if (action === 'press') {
    spec = {
      locator: locatorToApi(step),
      key: (step.key || '').trim()
    }
  } else if (action === 'expect') {
    if (step.expectKind === 'url') {
      spec = { kind: 'url', url: (step.expectUrl || '').trim() }
    } else if (step.expectKind === 'visible' || step.expectKind === 'hidden') {
      spec = { kind: step.expectKind, locator: locatorToApi(step) }
    } else {
      spec = {
        kind: 'text',
        text: step.expectText == null ? '' : String(step.expectText),
        exact: !!step.expectExact
      }
    }
  } else if (action === 'screenshot') {
    spec = { name: (step.screenshotName || '').trim() }
  } else if (action === 'http') {
    const assertions = (step.httpAssertions || []).map(item => {
      if (item.type === 'json') {
        return {
          type: 'json',
          path: (item.path || '').trim(),
          expect: item.expectText == null ? '' : String(item.expectText)
        }
      }
      return {
        type: 'status',
        expect: Number(item.expectStatus) || 200
      }
    })
    const extracts = []
    ;(step.httpExtracts || []).forEach((item, extractIndex) => {
      const asName = (item.as || '').trim()
      const extractPath = (item.path || '').trim()
      if (!asName && !extractPath) {
        return
      }
      if (!asName || !extractPath) {
        throw localError(prefix + '.spec.extracts[' + extractIndex + ']', '提取需要变量名和路径')
      }
      extracts.push({ as: asName, path: extractPath })
    })
    spec = {
      method: step.httpMethod || 'GET',
      url: (step.httpUrl || '').trim(),
      headers: parseJsonObject(step.httpHeaders, prefix + '.spec.headers'),
      query: parseJsonObject(step.httpQuery, prefix + '.spec.query'),
      body: parseBody(step.httpBody, prefix + '.spec.body'),
      assertions: assertions,
      extracts: extracts
    }
  }
  return {
    seq: index + 1,
    name: (step.name || '').trim(),
    action: action,
    spec: spec
  }
}

export function caseToPayload(form) {
  const errors = []
  const steps = []
  ;(form.steps || []).forEach((step, index) => {
    try {
      steps.push(stepToApi(step, index))
    } catch (error) {
      errors.push({ path: error.path || ('steps[' + index + ']'), message: error.message })
    }
  })
  if (!form.project_id) {
    errors.unshift({ path: 'project_id', message: '请选择项目' })
  }
  if (!(form.name || '').trim()) {
    errors.unshift({ path: 'name', message: '请填写名称' })
  }
  return {
    errors: errors,
    payload: errors.length ? null : {
      name: form.name.trim(),
      group: form.group == null ? '' : String(form.group),
      project_id: form.project_id,
      stop_on_fail: !!form.stop_on_fail,
      browser: form.browser || '',
      steps: steps
    }
  }
}
