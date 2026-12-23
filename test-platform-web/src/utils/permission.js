export function canOperate(roles) {
  const list = roles || []
  return list.indexOf('admin') !== -1 ||
    list.indexOf('tester') !== -1 ||
    list.indexOf('editor') !== -1
}

export function parseMaybeJson(value) {
  if (value == null || value === '') {
    return ''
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

export function parseJsonOrRaw(text) {
  if (text == null || String(text).trim() === '') {
    return {}
  }
  if (typeof text === 'object') {
    return text
  }
  try {
    return JSON.parse(text)
  } catch (e) {
    return text
  }
}
