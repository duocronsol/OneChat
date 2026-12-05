export function formatNativeReply(message,kind,members){
 const self=members.find(m=>m.self)?.name||''
 const peer=kind==='DM'?(members.find(m=>!m.self)?.name||''):''
 return String(message||'').replace(/\{\{\s*(name|first_name|agent)\s*\}\}/g,(match,key)=>key==='agent'?self:peer?(key==='name'?peer:peer.trim().split(/\s+/)[0]):match)
}
export function insertNativeReply(draft,reply,start,end,max=4000){
 const a=Math.max(0,Math.min(draft.length,start)),b=Math.max(a,Math.min(draft.length,end))
 const value=draft.slice(0,a)+reply+draft.slice(b)
 return value.length<=max?{value,cursor:a+reply.length}:null
}
