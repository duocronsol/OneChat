export function nonce() {
  return Array.from(crypto.getRandomValues(new Uint8Array(16)), b => b.toString(16).padStart(2,'0')).join('')
}

// Only merge pages within the same authorized membership interval.
export function mergeActivity(previous, incoming, joinedSequence) {
  const rows = new Map()
  for (const row of [...previous, ...incoming]) {
    if (row.sequence > joinedSequence) rows.set(row.name,row)
  }
  return [...rows.values()].sort((a,b) => a.sequence - b.sequence)
}
export function mergeThreadList(previous,incoming) {
  return [...new Map([...previous,...incoming].map(row=>[row.name,row])).values()]
}
