export const INTERNAL_SECTIONS = Object.freeze([
  {kind:'Channel',label:'Channels',icon:'lucide-hash',createKind:'Channel'},
  {kind:'Group',label:'Groups',icon:'lucide-users',createKind:'Group'},
  {kind:'DM',label:'Direct messages',icon:'lucide-message-circle',createKind:'DM'},
])
export function emptySections(){
  return Object.fromEntries(INTERNAL_SECTIONS.map(({kind})=>[kind,{rows:[],next:null,loading:false,loaded:false,error:'',depth:1}]))
}
export function mergePage(rows,page,kind){
  return [...new Map([...rows,...page.filter(row=>row.kind===kind)].map(row=>[row.name,row])).values()]
}
export function loadedUnread(rows){
  return rows.filter(row=>Number(row.unread)>0).length
}
export function scopeKey(inbox,type){
  return JSON.stringify([inbox.view,inbox.status,inbox.link,inbox.label,inbox.channel,inbox.activity,inbox.search,type])
}
export function sectionExpanded(collapsed,kind,active,rows,search){
  return !!search || !collapsed[kind] || rows.some(row=>row.name===active)
}

// Internal threads have no customer SLA, status or integration filters.
export function compatibleInternalScope(inbox){
  return !inbox.channel&&!inbox.link&&!inbox.label&&(!inbox.status||inbox.status==="open")&&["all","unread","mentions","followups"].includes(inbox.view)
}
