const kinds = new Set(['Group', 'Channel'])
export const TEAM_FILTERS = Object.freeze({
  all: Object.freeze(['Group', 'Channel']),
  channels: Object.freeze(['Channel']),
  mentions: Object.freeze(['Group', 'Channel']),
})

export function teamScope(filter, search) {
  const valid = Object.hasOwn(TEAM_FILTERS, filter) ? filter : 'all'
  return { kinds: TEAM_FILTERS[valid], view: valid === 'mentions' ? 'mentions' : 'all', query: String(search || '').trim().slice(0, 100) }
}

export function teamCursor(value) {
  if (!value || typeof value.before_time !== 'string' || typeof value.before_name !== 'string' ||
      ![0, 1].includes(value.before_pin)) return null
  return { before_time: value.before_time, before_name: value.before_name, before_pin: value.before_pin }
}

export function mergeTeamPage(existing, page, kind) {
  if (!kinds.has(kind)) return []
  return [...new Map([...existing, ...(Array.isArray(page) ? page : [])]
    .filter(row => row?.kind === kind && typeof row.name === 'string' && row.name)
    .map(row => [row.name, row])).values()]
}

export function displayedTeams(sections, filter) {
  const rows = teamScope(filter, '').kinds.flatMap(kind => sections[kind]?.rows || [])
  const sort = (a, b) => Number(!!b.pinned) - Number(!!a.pinned) ||
    String(b.last_activity || '').localeCompare(String(a.last_activity || '')) || a.name.localeCompare(b.name)
  const result = [...rows].sort(sort)
  return { pinned: result.filter(row => row.pinned), recent: result.filter(row => !row.pinned) }
}
