const TYPE_LABEL = {
  status: '状态码',
  json: '接口返回',
  db: '数据库',
  http: '请求失败',
  extract: '提取失败',
  render: '变量未定义',
  internal: '内部错误'
}

const TYPE_SHORT = {
  status: '状态码',
  json: 'JSON',
  db: '库',
  http: 'HTTP',
  extract: '提取',
  render: '变量',
  internal: '内部'
}

export function typeLabel(type, short) {
  const map = short ? TYPE_SHORT : TYPE_LABEL
  return map[type] || type || '-'
}

export function emptyAssertion(type) {
  const kind = type || 'status'
  return {
    type: kind,
    expectStatus: 200,
    path: '',
    expectText: '',
    sql: ''
  }
}

export function emptyExtract() {
  return {
    as: '',
    path: ''
  }
}

export function emptyStep(host) {
  return {
    name: '',
    host: host || 'http://127.0.0.1:8000',
    uri: '/health',
    method: 'GET',
    headers: '{}',
    query: '{}',
    body: '{}',
    extracts: [],
    assertions: [emptyAssertion('status')]
  }
}

export function createEmptyCase() {
  return {
    id: null,
    name: '',
    group: '',
    stop_on_fail: false,
    renamedFrom: '',
    activeStep: 0,
    steps: [emptyStep()]
  }
}

export function formatJsonField(value) {
  if (value == null || value === '') {
    return '{}'
  }
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value, null, 2)
    } catch (e) {
      return String(value)
    }
  }
  if (typeof value === 'string') {
    try {
      return JSON.stringify(JSON.parse(value), null, 2)
    } catch (e) {
      return value
    }
  }
  return String(value)
}

export function parseReport(raw) {
  if (raw == null || raw === '') {
    return null
  }
  if (typeof raw === 'object') {
    return raw
  }
  if (typeof raw !== 'string') {
    return null
  }
  try {
    return JSON.parse(raw)
  } catch (e) {
    return null
  }
}

export function isChainCase(row) {
  if (!row) {
    return false
  }
  if (row.kind === 'chain') {
    return true
  }
  if (Number(row.step_count) > 1) {
    return true
  }
  return Array.isArray(row.steps) && row.steps.length > 1
}

export function chainCount(row) {
  if (row && Number(row.step_count) > 0) {
    return Number(row.step_count)
  }
  if (row && Array.isArray(row.steps) && row.steps.length) {
    return row.steps.length
  }
  return 1
}

export function stepDisplayName(step, index) {
  if (step && step.name) {
    return step.name
  }
  return '接口 ' + ((index == null ? 0 : index) + 1)
}

export function isChainReport(report) {
  return !!(report && (report.kind === 'chain' || (Array.isArray(report.steps) && report.steps.length > 1)))
}

export function assertionSummary(row) {
  if (isChainCase(row)) {
    const steps = row.steps || []
    if (steps.length) {
      return steps.map((item, index) => stepDisplayName(item, index)).join(' → ')
    }
    return chainCount(row) + ' 个接口'
  }
  const list = (row && row.assertions) || []
  if (!list.length) {
    return '-'
  }
  const types = []
  list.forEach(item => {
    const label = TYPE_SHORT[item.type]
    if (label && types.indexOf(label) === -1) {
      types.push(label)
    }
  })
  return list.length + ' 步 · ' + types.join(' / ')
}

export function lastResultText(row) {
  const report = parseReport(row && row.last_response)
  if (row && row.status === 'running') {
    return '执行中'
  }
  if (!report) {
    if (row && row.status === 'PASS') {
      return 'PASS'
    }
    if (row && row.status === 'Failed') {
      return 'Failed'
    }
    return '-'
  }
  if (row && row.status === 'PASS') {
    return 'PASS'
  }
  if (isChainReport(report)) {
    if (report.failed_step) {
      return 'Failed · 第 ' + report.failed_step + ' 个接口（' + typeLabel(report.failed_type, true) + '）'
    }
    return row && row.status === 'Failed' ? 'Failed' : 'PASS'
  }
  if (report.failed_step === 0) {
    return 'Failed · 请求失败'
  }
  if (report.failed_step) {
    return 'Failed · 第 ' + report.failed_step + ' 步 ' + typeLabel(report.failed_type, true)
  }
  return row && row.status === 'Failed' ? 'Failed' : 'PASS'
}

export function resultTitle(report, status) {
  if (status === 'PASS' || (report && report.failed_step == null && status !== 'Failed')) {
    return 'PASS'
  }
  if (!report) {
    return status === 'Failed' ? 'Failed' : (status || '结果')
  }
  if (isChainReport(report)) {
    if (report.failed_step) {
      return 'Failed · 第 ' + report.failed_step + ' 个接口（' + typeLabel(report.failed_type) + '）'
    }
    return status === 'Failed' ? 'Failed' : (status || '结果')
  }
  if (report.failed_step === 0) {
    return 'Failed · 请求失败（HTTP）'
  }
  if (report.failed_step) {
    return 'Failed · 第 ' + report.failed_step + ' 步（' + typeLabel(report.failed_type) + '）'
  }
  return status || '结果'
}

export function formatExpect(value) {
  if (value == null) {
    return '-'
  }
  if (typeof value === 'object') {
    if (Object.prototype.hasOwnProperty.call(value, 'exists')) {
      return value.exists === false ? '无行' : '查到行'
    }
    try {
      return JSON.stringify(value)
    } catch (e) {
      return String(value)
    }
  }
  return String(value)
}

export function formatActual(value) {
  if (value == null || value === '') {
    return '-'
  }
  if (typeof value === 'object') {
    try {
      return JSON.stringify(value)
    } catch (e) {
      return String(value)
    }
  }
  return String(value)
}

export function formatExtractSummary(extracts) {
  if (!extracts) {
    return ''
  }
  if (Array.isArray(extracts)) {
    return extracts.map(item => item.as || item.name).filter(Boolean).join(', ')
  }
  if (typeof extracts === 'object') {
    return Object.keys(extracts).map(key => key + '=' + extracts[key]).join(', ')
  }
  return ''
}

export function assertionToForm(item) {
  const row = emptyAssertion(item && item.type)
  if (!item) {
    return row
  }
  if (item.type === 'status') {
    row.expectStatus = Number(item.expect) || 200
  } else if (item.type === 'json') {
    row.path = item.path || ''
    if (Array.isArray(item.expect)) {
      row.expectText = item.expect.join(',')
    } else {
      row.expectText = item.expect == null ? '' : String(item.expect)
    }
  } else if (item.type === 'db') {
    row.sql = item.sql || ''
  }
  return row
}

export function parseJsonExpect(text) {
  const raw = text == null ? '' : String(text).trim()
  if (raw === '*') {
    return '*'
  }
  if (raw.indexOf(',') !== -1) {
    return raw.split(',').map(item => item.trim()).filter(Boolean)
  }
  return raw
}

export function formToAssertion(row) {
  if (row.type === 'status') {
    return {
      type: 'status',
      expect: Number(row.expectStatus) || 200
    }
  }
  if (row.type === 'json') {
    return {
      type: 'json',
      path: (row.path || '').trim(),
      expect: parseJsonExpect(row.expectText)
    }
  }
  return {
    type: 'db',
    sql: (row.sql || '').trim(),
    params: {},
    expect: { exists: true }
  }
}

export function stepToForm(step) {
  const assertions = ((step && step.assertions) || []).map(item => assertionToForm(item))
  const extracts = ((step && step.extracts) || []).map(item => ({
    as: item.as || item.name || '',
    path: item.path || ''
  }))
  return {
    name: (step && step.name) || '',
    host: (step && step.host) || 'http://127.0.0.1:8000',
    uri: (step && step.uri) || '',
    method: (step && step.method) || 'GET',
    headers: formatJsonField(step && step.headers),
    query: formatJsonField(step && step.query),
    body: formatJsonField(step && step.body),
    extracts: extracts,
    assertions: assertions.length ? assertions : [emptyAssertion('status')]
  }
}

export function formToStep(step, parseJson) {
  const extracts = (step.extracts || []).filter(item => {
    return (item.as || '').trim() && (item.path || '').trim()
  }).map(item => ({
    as: item.as.trim(),
    path: item.path.trim()
  }))
  return {
    name: (step.name || '').trim(),
    host: (step.host || '').replace(/\/$/, ''),
    uri: step.uri || '',
    method: step.method || 'GET',
    headers: parseJson(step.headers),
    query: parseJson(step.query),
    body: parseJson(step.body),
    extracts: extracts,
    assertions: (step.assertions || []).map(item => formToAssertion(item))
  }
}

export function caseToForm(row) {
  const source = (row && Array.isArray(row.steps) && row.steps.length)
    ? row.steps
    : [{
      name: '',
      host: row.host,
      uri: row.uri,
      method: row.method,
      headers: row.headers,
      query: row.query,
      body: row.body,
      extracts: [],
      assertions: (row && row.assertions) || []
    }]
  return {
    id: row.id || null,
    name: row.name,
    group: row.group || '',
    stop_on_fail: !!row.stop_on_fail,
    renamedFrom: row.renamed_from || '',
    activeStep: 0,
    steps: source.map(item => stepToForm(item))
  }
}

export function findIncompleteExtract(steps) {
  const list = steps || []
  for (let i = 0; i < list.length; i += 1) {
    const extracts = list[i].extracts || []
    for (let j = 0; j < extracts.length; j += 1) {
      const name = (extracts[j].as || '').trim()
      const path = (extracts[j].path || '').trim()
      if ((name && !path) || (!name && path)) {
        return { stepIndex: i, extract: extracts[j] }
      }
    }
  }
  return null
}

export function findDbWithoutWhere(steps) {
  const list = steps || []
  for (let i = 0; i < list.length; i += 1) {
    const assertions = list[i].assertions || []
    for (let j = 0; j < assertions.length; j += 1) {
      if (assertions[j].type === 'db' && !sqlHasWhere(assertions[j].sql)) {
        return { stepIndex: i, assertion: assertions[j] }
      }
    }
  }
  return null
}

export function sqlHasWhere(sql) {
  const cleaned = String(sql || '')
    .replace(/\/\*[\s\S]*?\*\//g, ' ')
    .replace(/--[^\n]*/g, ' ')
    .replace(/#[^\n]*/g, ' ')
    .trim()
  return /^\s*select\b/i.test(cleaned) && /\bwhere\b/i.test(cleaned)
}

export function resultSteps(report) {
  const list = (report && report.assertions) || []
  return list.slice().sort((a, b) => (a.seq || 0) - (b.seq || 0)).map(item => {
    let result = '未跑'
    if (item.skipped) {
      result = '跳过'
    } else if (item.passed === true) {
      result = '通过'
    } else if (item.passed === false) {
      result = '失败'
    }
    return {
      seq: item.seq,
      type: item.type,
      result: result,
      expect: formatExpect(item.expect),
      actual: item.skipped ? '—' : formatActual(item.actual),
      message: item.message || (item.path ? 'path=' + item.path : ''),
      skipped: !!item.skipped,
      passed: item.passed
    }
  })
}

export function resultInterfacePanels(report) {
  const steps = (report && report.steps) || []
  return steps.slice().sort((a, b) => (a.seq || 0) - (b.seq || 0)).map((step, index) => {
    let result = '未跑'
    if (step.skipped) {
      result = '跳过'
    } else if (step.passed === true) {
      result = '通过'
    } else if (step.passed === false) {
      result = '失败'
    }
    return {
      seq: step.seq == null ? index + 1 : step.seq,
      name: step.name || ('接口 ' + (step.seq == null ? index + 1 : step.seq)),
      result: result,
      passed: step.passed,
      skipped: !!step.skipped,
      status_code: step.status_code,
      failed_step: step.failed_step,
      failed_type: step.failed_type,
      message: step.message,
      extracts: formatExtractSummary(step.extracts),
      assertions: resultSteps({ assertions: step.assertions })
    }
  })
}
