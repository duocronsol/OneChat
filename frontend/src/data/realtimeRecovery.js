// Keep the authoritative recent page, older loaded pages, optimistic sends,
// and messages that arrived over the socket after the request started.
// Never use this as a substitute for server authorization.
const key = row => `${row.kind === 'note' ? 'note' : 'message'}-${row.name}`
export function mergeRecentMessages(rows, current, hasMore) {
  const oldest = rows[0]?.creation
  const newest = rows.at(-1)?.creation
  const retained = current.filter(row => row.pending ||
    (hasMore && oldest && row.creation < oldest) ||
    (newest && row.creation > newest))
  const merged = new Map([...retained, ...rows].map(row => [key(row), row]))
  return [...merged.values()].sort((a,b) =>
    Number(!!a.pending) - Number(!!b.pending) ||
    String(a.creation).localeCompare(String(b.creation)) ||
    key(a).localeCompare(key(b)))
}
