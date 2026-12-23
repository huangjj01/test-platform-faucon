import fieldHelp from './fixFieldHelp'

const supplemental = {
  39: { 0: '新单', 1: '部分成交', 2: '全部成交', 4: '已撤', 5: '已改单', 6: '待撤', 8: '拒绝', A: '待报', E: '待改单' },
  150: { 0: '新单确认', 1: '部分成交', 2: '全部成交', 4: '撤单确认', 5: '改单确认', 6: '待撤', 8: '拒绝', A: '待报', E: '待改单', F: '成交' },
  54: { 1: '买入', 2: '卖出' },
  40: { 1: '市价', 2: '限价' },
  15: { 0: '人民币', 1: '美元', 2: '港币' },
  207: { 1: '上交所' }
}

function children(node, name) {
  return Array.from(node.children).filter(child => child.tagName === name)
}

export function readDictionary(xml) {
  const root = new DOMParser().parseFromString(xml, 'application/xml').documentElement
  if (root.tagName !== 'fix') throw new Error('FIX XML 字典格式无效')
  const fields = {}
  const byName = {}
  const messages = {}
  for (const field of root.querySelectorAll('fields > field')) {
    const tag = field.getAttribute('number')
    const name = field.getAttribute('name')
    const values = { ...supplemental[tag] }
    for (const value of children(field, 'value')) {
      values[value.getAttribute('enum')] = value.getAttribute('description')
    }
    fields[tag] = {
      name,
      type: field.getAttribute('type'),
      description: field.getAttribute('description') || fieldHelp[tag] || '',
      values
    }
    byName[name] = tag
  }
  function groupDefinition(node) {
    const entries = Array.from(node.children).filter(child => ['field', 'group'].includes(child.tagName))
    return {
      start: entries.length ? byName[entries[0].getAttribute('name')] : null,
      members: entries.map(child => byName[child.getAttribute('name')]),
      groups: groupsFor(node)
    }
  }
  function groupsFor(node) {
    const groups = {}
    for (const group of children(node, 'group')) groups[byName[group.getAttribute('name')]] = groupDefinition(group)
    return groups
  }
  for (const msg of root.querySelectorAll('messages > message')) {
    messages[msg.getAttribute('msgtype')] = { name: msg.getAttribute('name'), groups: groupsFor(msg) }
  }
  return { fields, messages, version: `FIX.${root.getAttribute('major')}.${root.getAttribute('minor')}` }
}

function tokenize(line) {
  // Split printable separators only immediately before a numeric Tag assignment.
  const separator = ['\x01', '^A', '\\x01', '\\u0001', '|', '\t']
    .find(candidate => line.includes(candidate))
  const start = /(?:^|[\s(\[|])([1-9][0-9]{0,8})=/.exec(line)
  if (!start) return []
  const body = line.slice(start.index + start[0].length - start[1].length - 1).trim()
  const parts = separator
    ? body.split(separator).reduce((fields, part) => {
      if (/^\s*[1-9][0-9]*=/.test(part) || !fields.length) fields.push(part)
      else if (part && !/^\s*[)\]]\s*$/.test(part)) fields[fields.length - 1] += separator + part
      return fields
    }, [])
    : body.split(/\s+(?=[1-9][0-9]*=)/)
  return parts.flatMap(part => {
    const match = /^\s*([1-9][0-9]*)=([\s\S]*)$/.exec(part)
    if (!match) return []
    const [, tag, value] = match
    return [{ tag, value: (tag === '10' ? value.replace(/^(\d{3})[)\]]\s*$/, '$1') : value).trimEnd() }]
  })
}

function labelGroups(fields, groups) {
  function readGroup(index, definition, count, parent) {
    for (let groupIndex = 1; groupIndex <= count && fields[index] && fields[index].tag === definition.start; groupIndex++) {
      const path = parent + '[' + groupIndex + ']'
      do {
        const field = fields[index++]
        field.group = path
        const child = definition.groups[field.tag]
        if (child) index = readGroup(index, child, Number(field.value), path + '/' + field.tag)
      } while (fields[index] && fields[index].tag !== definition.start && definition.members.includes(fields[index].tag))
    }
    return index
  }
  for (let i = 0; i < fields.length; i++) {
    const group = groups[fields[i].tag]
    if (group) i = readGroup(i + 1, group, Number(fields[i].value), fields[i].tag) - 1
  }
}

export function parseFix(input, dictionary) {
  const messages = []
  let fields = []
  let direction = ''
  let timestamp = ''
  let lineNumber = 0
  let context = ''
  function flush() {
    if (fields.length) {
      const tags = Object.create(null)
      for (const field of fields) {
        if (!(field.tag in tags)) tags[field.tag] = field.value
      }
      const definition = dictionary.messages[tags[35]]
      if (definition) labelGroups(fields, definition.groups)
      const name = definition ? definition.name : '未知消息'
      const raw = fields.map(field => field.tag + '=' + field.value).join('|') + '|'
      messages.push({ id: messages.length + 1, fields, tags, name, raw, direction,
        timestamp: tags[52] || timestamp, line: lineNumber })
    }
    fields = []
    direction = ''
    timestamp = ''
  }
  input.split(/\r?\n/).forEach((line, index) => {
    const tokens = tokenize(line)
    if (!tokens.length) {
      if (line.trim()) { flush(); context = line }
      return
    }
    const standalone = tokens.some(field => field.tag === '35') && fields.some(field => field.tag === '35')
    if (standalone) flush()
    for (const field of tokens) {
      if (field.tag === '8' && /^FIX/.test(field.value)) flush()
      if (!fields.length) {
        lineNumber = index + 1
        const hint = context + ' ' + line.slice(0, 160)
        direction = /\bincoming\b/i.test(hint) ? '接收' : /\boutgoing\b/i.test(hint) ? '发送' : ''
        timestamp = (hint.match(/\d{8}-\d\d:\d\d:\d\d(?:\.\d+)?/) || [])[0] || ''
        context = ''
      }
      fields.push(field)
      if (field.tag === '10') flush()
    }
  })
  flush()
  return messages
}

export function tagDescription(dictionary, field) {
  if (['35', '372'].includes(field.tag)) {
    const message = dictionary.messages[field.value]
    return message ? message.name : ''
  }
  const tag = dictionary.fields[field.tag]
  return tag ? tag.values[field.value] || '' : ''
}

export function orderChain(messages, selected) {
  function identifiers(message) {
    const tags = message.tags
    const session = [tags[49] || '', tags[56] || ''].sort().join('/')
    const id = value => session + ':client:' + value
    const keys = [tags[11], tags[41], tags[379]].filter(Boolean).map(id)
    if (tags[37] && !['NONE', '0'].includes(tags[37])) keys.push(session + ':order:' + tags[37])
    return keys
  }
  const index = new Map()
  const keyLists = messages.map(identifiers)
  keyLists.forEach((keys, i) => keys.forEach(key => {
    if (!index.has(key)) index.set(key, [])
    index.get(key).push(i)
  }))
  const seen = new Set([selected.id - 1])
  const usedKeys = new Set()
  const queue = [selected.id - 1]
  for (let i = 0; i < queue.length; i++) {
    for (const key of keyLists[queue[i]]) {
      if (usedKeys.has(key)) continue
      usedKeys.add(key)
      for (const position of index.get(key)) {
        if (!seen.has(position)) {
          seen.add(position)
          queue.push(position)
        }
      }
    }
  }
  return new Set(queue.map(position => messages[position].id))
}
