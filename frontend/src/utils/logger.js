// Structured client logging. Swap the sink here if an error tracker is added;
// call sites stay unchanged.
const SINK = {
  error: (entry) => console.error('[sms]', entry),
  info: (entry) => console.info('[sms]', entry),
}

function normalise(value) {
  if (value instanceof Error) return { name: value.name, message: value.message }
  if (value && typeof value === 'object') {
    const data = value.response?.data ?? value
    if (typeof data === 'string') return data
    try { return JSON.parse(JSON.stringify(data)) } catch { return String(data) }
  }
  return value
}

export function logError(...args) {
  SINK.error({ at: new Date().toISOString(), level: 'error', args: args.map(normalise) })
}

export function logInfo(...args) {
  SINK.info({ at: new Date().toISOString(), level: 'info', args: args.map(normalise) })
}
