import fs from 'fs'
import path from 'path'

describe('benchmark page contract', () => {
  const source = fs.readFileSync(
    path.resolve(__dirname, '../../../src/views/benchmark/index.vue'),
    'utf8'
  )

  it('does not expose the obsolete expansion control', () => {
    expect(source).not.toContain('扩容')
    expect(source).not.toContain('openExpansion')
    expect(source).not.toContain('submitExpansion')
    expect(source).not.toContain("url: '/benchmark/expansion'")
  })

  it('uses Kubernetes resource terminology and exposes an HTTP body field', () => {
    expect(source).toContain('CPU Request')
    expect(source).toContain('CPU Limit')
    expect(source).toContain('Memory Request')
    expect(source).toContain('Memory Limit')
    expect(source).toContain('label="Body"')
    expect(source).toContain('msg: this.editForm.msg')
    expect(source).not.toContain('label="请求路径"')
    expect(source).not.toContain('path: this.editForm.path')
  })
})
