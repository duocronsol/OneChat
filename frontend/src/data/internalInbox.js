// Separate source cursor and permissions, shared list presentation.
// Never persist internal previews or membership in browser storage.
import { reactive } from 'vue'
import { call } from 'frappe-ui'
import { embedded } from '@/data/embed'
import { session } from '@/data/session'

export const internalInbox=reactive({enabled:false,checked:false,rows:[],next:null,loading:false,error:'',counts:{open:0,unread:0,mentions:0},type:'all',newDialog:0})
let checking,token=0,countToken=0
export async function checkInternal(){
  if(embedded||session.user.name==='Guest')return false
  if(internalInbox.checked)return internalInbox.enabled
  if(!checking)checking=call('onechat.collaboration.api.status').then(r=>{internalInbox.checked=true;internalInbox.enabled=!!r.enabled;return internalInbox.enabled}).catch(()=>false).finally(()=>{checking=null})
  return checking
}
export function compatibleScope(inbox){return !inbox.channel&&!inbox.link&&!inbox.label&&(!inbox.status||inbox.status==='open')&&['all','unread','mentions'].includes(inbox.view)}
export function internalAllowed(inbox){
  return internalInbox.enabled&&internalInbox.type!=='external'&&compatibleScope(inbox)
}
export function externalAllowed(inbox){return internalInbox.type!=='internal'||!compatibleScope(inbox)}
export async function loadInternal(inbox,more=false){
  const g=++token
  if(!internalAllowed(inbox)){internalInbox.rows=[];internalInbox.next=null;internalInbox.loading=false;return}
  internalInbox.loading=true;internalInbox.error=''
  try{
    const r=await call('onechat.collaboration.api.list_threads',{query:String(inbox.search||'').slice(0,100),view:inbox.view,activity_filter:inbox.activity,...(more?internalInbox.next||{}:{})})
    if(g!==token)return
    internalInbox.rows=more?[...new Map([...internalInbox.rows,...r.rows].map(x=>[x.name,x])).values()]:r.rows
    internalInbox.next=r.next
  }catch(e){if(g===token){internalInbox.rows=[];internalInbox.next=null;internalInbox.error=e?.messages?.[0]||e?.message||'Could not load internal conversations'}}
  finally{if(g===token)internalInbox.loading=false}
}
export async function refreshInternalCounts(){
  if(!internalInbox.enabled)return
  const g=++countToken
  try{const result=await call('onechat.collaboration.api.inbox_counts');if(g===countToken)internalInbox.counts=result}catch{if(g===countToken)internalInbox.counts={open:0,unread:0,mentions:0}}
}
export function setConversationType(value){
  if(['all','internal','external'].includes(value))internalInbox.type=value
}

export function invalidateInternal(inbox){
  ++token;++countToken
  internalInbox.rows=[];internalInbox.next=null;internalInbox.loading=false
  internalInbox.counts={open:0,unread:0,mentions:0}
  void loadInternal(inbox);void refreshInternalCounts()
}
