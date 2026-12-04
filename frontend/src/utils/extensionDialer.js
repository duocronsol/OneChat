export function normalizeExtension(value) {
  return String(value ?? '').replace(/[^0-9]/g, '').slice(0, 4)
}

export function extensionMatches(rows, value) {
  const number = normalizeExtension(value)
  if (!number) return []
  return rows.filter(row => row.extension && String(row.extension).startsWith(number))
}

export function exactExtension(rows, value) {
  const number = normalizeExtension(value)
  if (!/^[2-8][0-9]{3}$/.test(number)) return null
  return rows.find(row => String(row.extension) === number) || null
}
