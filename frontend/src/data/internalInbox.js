// Independent authorized cursors prevent a busy DM stream hiding channels.
import { reactive } from 'vue'
import {reconcileRows,accessFailure,sameSnapshot} from '@/utils/stableRefresh'
import { call } from 'frappe-ui'
import { embedded } from '@/data/embed'
import { session } from '@/data/session'
import { INTERNAL_SECTIONS, emptySections, mergePage, scopeKey } from '@/utils/conversationSections'

export const internalInbox=reactive({
  enabled:false,checked:false,sections:emptySections(),
  get rows(){return INTERNAL_SECTIONS.flatMap(({kind})=>this.sections[kind].rows)},
  get loading(){return INTERNAL_SECTIONS.some(({kind})=>this.sections[kind].loading)},
  counts:{open:0,unread:0,mentions:0},type:'all',newDialog:0,newKind:'DM'
})
let checking,scope='',epoch=0,countToken=0
const tokens=Object.fromEntries(INTERNAL_SECTIONS.map(({kind})=>[kind,0]))
const REFRESH_DEPTH=4
const running=new Map()
const lastSuccess=new Map()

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
function clearSections(){
  ++epoch;running.clear();lastSuccess.clear()
  internalInbox.sections=emptySections()
}
async function loadSection(inbox,kind,more){
  const section=internalInbox.sections[kind]
  if(!section||running.has(kind)||(more&&!section.next))return
  const g=++tokens[kind],e=epoch
  const current=()=>g===tokens[kind]&&e===epoch
  running.set(kind,g)
  const foreground=more||!section.loaded
  if(foreground){section.loading=true;section.error=''}
  const args={kind,query:String(inbox.search||'').slice(0,100),view:inbox.view,activity_filter:inbox.activity}
  let rows=more?section.rows:[],next=more?section.next:null
  // Refresh already loaded pages from authorized server data, never retain
  // old tails that might contain revoked memberships. Cap automatic work.
  const pages=more?1:Math.min(section.depth,REFRESH_DEPTH)
  try{
    for(let i=0;i<pages;i++){
      const r=await call('onechat.collaboration.api.list_threads',{...args,...(next||{})})
      if(!current())return
      rows=mergePage(rows,r.rows||[],kind);next=r.next
      if(!next)break
    }
    if(current()){section.rows=reconcileRows(section.rows,rows);section.next=next;section.depth=more?section.depth+1:pages;section.loaded=true;section.error='';lastSuccess.set(kind,Date.now())}
  }catch(e){if(current()){if(accessFailure(e)||!section.loaded||Date.now()-(lastSuccess.get(kind)||0)>60000){section.rows=[];section.next=null;section.depth=1;section.loaded=false;section.error=e?.messages?.[0]||'Could not load internal conversations'}}}
  finally{if(running.get(kind)===g)running.delete(kind);if(current())section.loading=false}
}
export async function loadInternal(inbox,more=false,kind=null){
  const key=scopeKey(inbox,internalInbox.type)
  if(!internalAllowed(inbox)){scope='';clearSections();return}
  if(scope!==key){scope=key;clearSections();more=false}
  if(kind&&internalInbox.sections[kind])return loadSection(inbox,kind,more)
  return Promise.all(INTERNAL_SECTIONS.map(({kind})=>loadSection(inbox,kind,false)))
}
export async function refreshInternalCounts(){
  if(!internalInbox.enabled)return
  const g=++countToken
  try{const result=await call('onechat.collaboration.api.inbox_counts');if(g===countToken&&!sameSnapshot(internalInbox.counts,result))internalInbox.counts=result}catch(e){if(g===countToken&&accessFailure(e))internalInbox.counts={open:0,unread:0,mentions:0}}
}
export function setConversationType(value){
  if(['all','internal','external'].includes(value))internalInbox.type=value
}
export function requestInternalConversation(kind='DM'){
  internalInbox.newKind=INTERNAL_SECTIONS.some(s=>s.createKind===kind)?kind:'DM'
  internalInbox.newDialog++
}
export function invalidateInternal(inbox){
  ++countToken;scope='';clearSections()
  internalInbox.counts={open:0,unread:0,mentions:0}
  void loadInternal(inbox);void refreshInternalCounts()
}
