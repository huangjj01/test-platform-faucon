import fs from 'fs'
import path from 'path'

describe('dashboard page contract', () => {
  const source = fs.readFileSync(
    path.resolve(__dirname, '../../../src/views/dashboard/index.vue'),
    'utf8'
  )

  it('exposes the three platform activity sections', () => {
    expect(source).toContain('接口自动化')
    expect(source).toContain('性能测试')
    expect(source).toContain('DMA 自动化')
    expect(source).toContain('Mock 调用')
    expect(source).toContain('getDashboardOverview')
  })

  it('includes DMA in the execution trend total', () => {
    expect(source).toContain('item.automation + item.performance + item.dma + item.mock_calls')
    expect(source).toContain('class="trend-bar dma"')
  })
})
