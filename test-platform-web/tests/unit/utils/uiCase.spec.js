import { caseFromApi, caseToPayload, emptyCaseForm, formatDuration, stepPreview } from '@/utils/uiCase'

describe('uiCase', () => {
  it('builds a goto payload and keeps seq contiguous', () => {
    const form = emptyCaseForm()
    form.name = '登录后下单'
    form.group = '交易'
    form.project_id = 1
    form.steps[0].name = '打开登录页'
    form.steps[0].path = '/login'
    const built = caseToPayload(form)
    expect(built.errors).toEqual([])
    expect(built.payload.steps).toEqual([
      { seq: 1, name: '打开登录页', action: 'goto', spec: { path: '/login' }}
    ])
    expect(built.payload.browser).toBe('')
    expect(built.payload.stop_on_fail).toBe(true)
  })

  it('round-trips a fill step and an http extract', () => {
    const form = caseFromApi({
      id: 3,
      name: '下单',
      group: '',
      project_id: 2,
      browser: 'chromium',
      stop_on_fail: false,
      status: 'failed',
      last_run_id: 8,
      steps: [
        {
          seq: 1,
          name: '输入账号',
          action: 'fill',
          spec: { locator: { by: 'testid', value: 'account' }, value: '${account}' }
        },
        {
          seq: 2,
          name: '',
          action: 'http',
          spec: {
            method: 'GET',
            url: '${base_url}/api/buying-power',
            headers: {},
            query: {},
            body: null,
            assertions: [{ type: 'json', path: 'buyingPower', expect: '*' }],
            extracts: [{ as: 'buyingPower', path: 'buyingPower' }]
          }
        }
      ]
    })
    const built = caseToPayload(form)
    expect(built.errors).toEqual([])
    expect(built.payload.steps[0].spec.value).toBe('${account}')
    expect(built.payload.steps[1].spec.extracts).toEqual([{ as: 'buyingPower', path: 'buyingPower' }])
    expect(built.payload.steps[1].seq).toBe(2)
    expect(form.steps[1].originSeq).toBe(2)
  })

  it('rejects a half-filled extract before calling the API', () => {
    const form = emptyCaseForm()
    form.name = '接口'
    form.project_id = 1
    form.steps[0].action = 'http'
    form.steps[0].httpUrl = '${base_url}/health'
    form.steps[0].httpExtracts = [{ as: 'token', path: '' }]
    const built = caseToPayload(form)
    expect(built.payload).toBeNull()
    expect(built.errors[0].path).toBe('steps[0].spec.extracts[0]')
  })

  it('formats list fields', () => {
    expect(formatDuration(null)).toBe('—')
    expect(formatDuration(18600)).toBe('18.6 秒')
    expect(stepPreview({ step_names: ['打开', '输入', '提交'], step_count: 10 })).toBe('打开 → 输入 → 提交…')
  })
})
