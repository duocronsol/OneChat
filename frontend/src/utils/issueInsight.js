// The backend supplies all counts from permission-aware queries, not list pages.
const palettes = {
  done: {theme:'green', color:'var(--ink-green-6, #29976d)'},
  open: {theme:'blue', color:'var(--ink-blue-6, #3478c8)'},
  waiting: {theme:'orange', color:'var(--ink-amber-6, #cb8c23)'},
  blocked: {theme:'red', color:'var(--ink-red-6, #d25555)'},
  neutral: {theme:'gray', color:'var(--ink-gray-5, #9299a3)'},
}
const custom = [
  {theme:'gray',color:'var(--ink-purple-6, #8a6dc4)'},
  {theme:'gray',color:'var(--ink-cyan-6, #268a9c)'},
  {theme:'gray',color:'var(--ink-pink-6, #c55b8c)'},
  {theme:'gray',color:'var(--ink-gray-5, #9299a3)'},
]
export function statusMeta(status, index = 0) {
  const key = String(status || '').trim().toLowerCase()
  if (['resolved','closed','completed','complete','done'].includes(key)) return palettes.done
  if (['open','in progress','working','active','replied','ongoing'].includes(key)) return palettes.open
  if (['pending','waiting','on hold','hold','review','pending review'].includes(key)) return palettes.waiting
  if (['overdue','blocked','escalated','failed'].includes(key)) return palettes.blocked
  if (['cancelled','canceled','not set'].includes(key)) return palettes.neutral
  return custom[index % custom.length]
}
export function breakdown(summary) {
  if (!summary || !Array.isArray(summary.statuses) || !Number.isSafeInteger(summary.total) || summary.total < 0) return []
  const valid = summary.statuses.filter(row => typeof row.status === 'string' && Number.isSafeInteger(row.count) && row.count > 0)
  // Do not show a misleading proportional chart when the contract is incomplete.
  if (!summary.total || valid.reduce((sum,row)=>sum+row.count,0) !== summary.total) return []
  return valid.map((row,index)=>({...row,...statusMeta(row.status,index),percent:row.count / summary.total * 100}))
}
export function completedCount(summary, accepted = ['resolved','closed','completed','complete','done']) {
  return breakdown(summary).filter(row=>accepted.includes(row.status.toLowerCase())).reduce((sum,row)=>sum+row.count,0)
}
export function projectPercent(value) {
  if (value === null || value === undefined || value === '') return null
  const n = Number(value)
  return Number.isFinite(n) ? Math.round(Math.max(0,Math.min(100,n))) : null
}
