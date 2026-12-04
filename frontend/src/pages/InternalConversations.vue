<template>
  <AppHeader :title="__('Internal conversations')">
    <template #actions>
      <Button variant="ghost" icon-left="lucide-inbox" :label="__('External')" @click="router.push({name:'Inbox'})" />
      <Button v-if="enabled && (!compact || !selected)" icon-left="lucide-plus" variant="solid" :label="__('New conversation')" @click="showCreate" />
    </template>
  </AppHeader>
  <div v-if="!enabled" class="flex flex-1 flex-col gap-3 p-6 text-sm text-ink-gray-6">
    <p v-if="checking">{{ __('Checking internal collaboration availability…') }}</p>
    <p v-else>{{ __('Internal collaboration is not enabled for this site or user.') }}</p>
    <ErrorMessage :message="error" />
  </div>
  <div v-else class="flex min-h-0 flex-1">
    <aside v-if="!compact || !selected" class="flex min-h-0 flex-col gap-2 border-r p-2" :class="compact?'flex-1':'w-72 shrink-0 2xl:w-80'">
      <div class="flex items-center gap-1 px-1">
        <FormControl class="min-w-0 flex-1" type="search" v-model="query" maxlength="100" :placeholder="__('Search conversations')" />
        <Button icon="lucide-refresh-cw" variant="ghost" :label="__('Refresh')" :loading="listBusy" @click="refresh" />
      </div>
      <div class="flex flex-wrap gap-1 px-1" role="group" :aria-label="__('Conversation filter')">
        <Button v-for="option in views" :key="option.value" size="sm" :label="__(option.label)" :variant="view===option.value?'subtle':'ghost'" :aria-pressed="view===option.value" @click="view=option.value" />
      </div>
      <ErrorMessage :message="listError" />
      <div class="min-h-0 flex-1 overflow-auto">
        <template v-for="category in categories" :key="category.kind">
          <div class="px-2 pb-1 pt-3 text-xs font-medium text-ink-gray-5">{{ __(category.title) }}</div>
          <RouterLink v-for="row in filtered.filter(r=>category.match(r))" :key="row.name"
            :to="{name:'InternalConversations',params:{thread:row.name}}"
            class="flex items-center gap-2 rounded-4 p-2.5 hover:bg-surface-gray-2 focus-visible:focus-ring"
            :class="selected===row.name?'bg-surface-gray-3':''">
            <Avatar v-if="row.kind==='DM'" :label="row.title" size="lg" />
            <span v-else class="flex size-9 shrink-0 items-center justify-center rounded-4 bg-surface-gray-2 text-ink-gray-7"><span :class="row.kind==='Channel'?'lucide-hash':'lucide-users'" class="size-4" aria-hidden="true"/></span>
            <div class="min-w-0 flex-1">
              <p class="truncate text-sm" :class="row.unread?'font-semibold':'font-medium'">{{ row.title }} <span v-if="row.muted" class="lucide-bell-off ml-1 inline-block size-3 text-ink-gray-5" :title="__('Muted')" /></p>
              <p class="truncate text-xs text-ink-gray-5">{{ row.kind==='DM'?__('Direct message'):(row.members?.length||0)+' '+__('members') }}</p>
            </div>
            <Badge v-if="row.unread" theme="green" variant="solid">{{ countLabel(row.unread) }}</Badge>
          </RouterLink>
        </template>
        <p v-if="!filtered.length && !listBusy" class="px-2 py-4 text-sm text-ink-gray-5">{{ __('No conversations yet') }}</p>
        <Button v-if="listNext" class="mt-2 w-full" variant="ghost" :label="__('Load more')" :loading="listBusy" @click="loadList(true)" />
      </div>
    </aside>
    <section v-if="selected" class="flex min-h-0 min-w-0 flex-1 flex-col bg-surface-base">
      <header class="flex h-14 shrink-0 items-center gap-2 border-b px-3">
        <Button v-if="compact" icon="lucide-arrow-left" variant="ghost" :label="__('Back')" @click="router.push({name:'InternalConversations'})" />
        <Avatar v-if="detail?.kind==='DM'" :label="detail.title" size="lg" />
        <span v-else class="lucide-users size-5 text-ink-gray-6" aria-hidden="true"/>
        <div class="min-w-0 flex-1">
          <p class="truncate text-base font-medium">{{ detail?.title||__('Conversation') }}</p>
          <p v-if="detail" class="text-xs text-ink-gray-5">{{ detail.members.length }} {{ __('members') }} · {{ __(detail.kind) }}</p>
        </div>
        <Dropdown v-if="detail" :options="preferenceOptions" align="end">
          <Button icon="lucide-ellipsis" variant="ghost" :label="__('Conversation preferences')" />
        </Dropdown>
        <Button v-if="detail" icon="lucide-users" variant="ghost" :label="__('Members')" @click="showMembers" />
        <Button v-if="detail" icon="lucide-phone" variant="ghost" disabled :label="__('Internal calling is not yet enabled')" />
      </header>
      <ErrorMessage class="px-3 py-1" :message="threadError" />
      <div ref="scroller" class="min-h-0 flex-1 overflow-auto px-3 py-4 sm:px-6" @scroll="onScroll">
        <div v-if="threadBusy&&!detail" class="text-sm text-ink-gray-5">{{ __('Loading conversation…') }}</div>
        <div v-if="detail" class="mx-auto flex max-w-3xl flex-col gap-3">
          <Button v-if="threadNext" variant="ghost" :label="__('Load older messages')" :loading="threadBusy" @click="loadThread(true)" />
          <div v-if="!timeline.length" class="py-12 text-center text-sm text-ink-gray-5">{{ __('Start the conversation with a message.') }}</div>
          <div v-for="row in timeline" :key="row.name">
            <div v-if="row.kind==='Message'" class="flex gap-2" :class="row.self?'justify-end':'justify-start'">
              <Avatar v-if="!row.self" :label="row.author" size="md" class="shrink-0"/>
              <div class="max-w-[85%] rounded-6 px-3 py-2" :class="row.self?'bg-surface-gray-3':'bg-surface-gray-2'">
                <p class="text-xs font-medium text-ink-gray-6">{{ row.self?__('You'):row.author }}</p>
                <div v-if="row.reply" class="mb-2 border-l-2 border-outline-gray-3 pl-2 text-xs text-ink-gray-6">
                  <span class="font-medium">{{ __('Reply') }}</span>
                  <p class="whitespace-pre-wrap break-words">{{ row.reply.body }}</p>
                </div>
                <Badge v-if="row.mentioned" theme="blue" size="sm">{{ __('Mentioned you') }}</Badge>
                <p class="whitespace-pre-wrap break-words text-sm text-ink-gray-9">{{ row.body }}</p>
                <div class="mt-2 flex flex-wrap items-center gap-1">
                  <Button v-for="reaction in row.reactions" :key="reaction.reaction" size="sm"
                    :variant="reaction.mine?'subtle':'ghost'" :aria-pressed="reaction.mine" :label="reactionLabel(reaction.reaction)+' '+reaction.count"
                    :disabled="reactionBusy" @click="react(row,reaction.reaction,!reaction.mine)" />
                  <Button size="sm" variant="ghost" icon="lucide-reply" :label="__('Reply')" @click="replyTo=row" />
                  <Dropdown :options="reactionOptions(row)" align="start">
                    <Button size="sm" variant="ghost" icon="lucide-smile" :label="__('React')" :disabled="reactionBusy" />
                  </Dropdown>
                </div>
                <p class="mt-1 text-right text-2xs text-ink-gray-5">{{ formatDateTime(row.creation) }}</p>
              </div>
            </div>
            <div v-else-if="row.kind==='Call'" class="flex items-center gap-3 rounded-6 border border-outline-gray-2 p-3">
              <span class="lucide-phone size-5 text-ink-gray-6" aria-hidden="true"/>
              <div><p class="text-sm font-medium">{{ __('Internal call') }} · {{ __(row.call_status||'Unknown') }}</p><p class="text-xs text-ink-gray-5">{{ formatDateTime(row.creation) }}</p></div>
            </div>
            <p v-else class="text-center text-xs text-ink-gray-5">{{ __(row.kind) }} · {{ formatDateTime(row.creation) }}</p>
          </div>
        </div>
      </div>
      <div v-if="detail" class="shrink-0 border-t bg-surface-base p-3">
        <div class="mx-auto max-w-3xl">
          <div v-if="replyTo" class="mb-2 flex items-center gap-2 rounded-4 bg-surface-gray-2 p-2">
            <div class="min-w-0 flex-1 text-xs"><p class="font-medium">{{ __('Replying to') }} {{ replyTo.author }}</p><p class="truncate">{{ replyTo.body }}</p></div>
            <Button variant="ghost" size="sm" icon="lucide-x" :label="__('Cancel reply')" @click="replyTo=null" />
          </div>
          <div v-if="mentionUsers.length" class="mb-2 flex flex-wrap gap-1">
            <Button v-for="person in mentionUsers" :key="person.user" size="sm" variant="subtle" :label="'@'+person.name" icon-right="lucide-x" @click="toggleMention(person)" />
          </div>
        </div>
        <div class="mx-auto flex max-w-3xl items-end gap-2">
          <Dropdown :options="mentionOptions" align="start" side="top">
            <Button variant="ghost" icon="lucide-at-sign" :label="__('Mention a member')" :disabled="!mentionOptions.length" />
          </Dropdown>
          <textarea v-model="draft" rows="2" maxlength="4000" :aria-label="__('Message')" :placeholder="__('Write a message…')"
            class="min-h-12 min-w-0 flex-1 resize-y rounded-6 border border-outline-gray-2 bg-surface-base px-3 py-2 text-sm text-ink-gray-9"
            @keydown.enter.exact.prevent="send"/>
          <Button icon="lucide-send" variant="solid" :label="__('Send')" :loading="sending" :disabled="!draft.trim()" @click="send" />
        </div>
      </div>
    </section>
    <div v-else-if="!compact" class="flex flex-1 items-center justify-center p-6 text-center text-sm text-ink-gray-5">{{ __('Choose an internal conversation or start a new one.') }}</div>
  </div>
  <ResponsiveDialog v-model:open="creating" :title="__('New conversation')" size="md">
    <div class="flex flex-col gap-3">
      <FormControl type="select" v-model="createKind" :label="__('Type')" :options="kindOptions" />
      <FormControl v-if="createKind!=='DM'" v-model="groupTitle" :label="__('Name')" type="text" />
      <FormControl v-model="agentQuery" type="text" :placeholder="__('Search agents')" />
      <ErrorMessage :message="dialogError" />
      <div class="max-h-64 overflow-auto">
        <button v-for="agent in availableAgents" :key="agent.user" type="button"
          class="flex w-full items-center gap-2 rounded-4 p-2 text-left hover:bg-surface-gray-2"
          :aria-pressed="chosen.includes(agent.user)" @click="selectAgent(agent.user)">
          <Avatar :label="agent.name" size="md"/><span class="min-w-0 flex-1 truncate text-sm">{{ agent.name }}</span>
          <span v-if="chosen.includes(agent.user)" class="lucide-check size-4 text-ink-green-7" aria-hidden="true"/>
        </button>
      </div>
      <p v-if="createKind!=='DM'" class="text-xs text-ink-gray-5">{{ __('Only invited members can see this conversation.') }}</p>
    </div>
    <template #actions>
      <Button variant="solid" :label="__('Open conversation')" :loading="dialogBusy" :disabled="!chosen.length || (createKind!=='DM'&&!groupTitle.trim())" @click="createConversation"/>
    </template>
  </ResponsiveDialog>
  <ResponsiveDialog v-model:open="membersOpen" :title="__('Conversation members')" size="md">
    <div v-if="detail" class="flex flex-col gap-3">
      <ErrorMessage :message="dialogError" />
      <div v-for="member in detail.members" :key="member.user" class="flex items-center gap-2">
        <Avatar :label="member.name" size="md"/>
        <div class="min-w-0 flex-1"><p class="truncate text-sm">{{ member.name }}</p><p class="text-xs text-ink-gray-5">{{ __(member.role) }}</p></div>
        <Button v-if="canManage&&!member.self&&member.role!=='Owner'" variant="ghost" :label="__('Remove')" :disabled="dialogBusy" @click="changeMember(member.user,false)" />
      </div>
      <template v-if="canManage">
        <div class="border-t pt-3 text-sm font-medium">{{ __('Add members') }}</div>
        <FormControl v-model="agentQuery" type="text" :placeholder="__('Search agents')" />
        <div class="max-h-40 overflow-auto">
          <button v-for="agent in availableAgents.filter(a=>!detail.members.some(m=>m.user===a.user))" :key="agent.user" type="button"
            :disabled="dialogBusy" class="flex w-full items-center gap-2 rounded-4 p-2 text-left hover:bg-surface-gray-2" @click="changeMember(agent.user,true)">
            <Avatar :label="agent.name" size="md"/><span class="flex-1 truncate text-sm">{{ agent.name }}</span><span class="lucide-plus size-4" aria-hidden="true"/>
          </button>
        </div>
        <p class="text-xs text-ink-gray-5">{{ __('New members see activity from the time they join.') }}</p>
      </template>
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Badge, Button, Dropdown, ErrorMessage, FormControl, call } from 'frappe-ui'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { useSocket } from '@/data/socket'
import { useUI } from '@/stores/ui'
import { countLabel, errorMessage, formatDateTime } from '@/utils/format'
import { mergeActivity, mergeThreadList, nonce } from '@/utils/internalConversation'
import { translate as __ } from '@/translation'
const props=defineProps({compact:Boolean})
const route=useRoute(), router=useRouter(), ui=useUI()
const selected=computed(()=>route.params.thread||null)
const enabled=ref(false), checking=ref(true), error=ref('')
const list=ref([]), listNext=ref(null), listBusy=ref(false), listError=ref(''), query=ref('')
const detail=ref(null), timeline=ref([]), threadNext=ref(null), threadBusy=ref(false), threadError=ref('')
const draft=ref(''), sending=ref(false), scroller=ref(null)
const replyTo=ref(null), mentionUsers=ref([]), reactionBusy=ref(false), preferenceBusy=ref(false), view=ref('all')
const views=[{value:'all',label:'All'},{value:'unread',label:'Unread'},{value:'mentions',label:'Mentions'}]
const prefs=ref({pinned:false,muted:false})
const creating=ref(false),membersOpen=ref(false),agents=ref([]),agentQuery=ref(''),chosen=ref([]),createKind=ref('DM'),groupTitle=ref('')
const dialogError=ref(''),dialogBusy=ref(false)
const kindOptions=[{label:__('Direct message'),value:'DM'},{label:__('Private group'),value:'Group'},{label:__('Private channel'),value:'Channel'}]
const categories=[{kind:'pinned',title:'Pinned',match:r=>r.pinned},{kind:'dm',title:'Direct messages',match:r=>!r.pinned&&r.kind==='DM'},{kind:'group',title:'Groups and channels',match:r=>!r.pinned&&r.kind!=='DM'}]
const filtered=computed(()=>list.value)
const mentionOptions=computed(()=>(detail.value?.members||[]).filter(m=>!m.self).map(m=>({label:'@'+m.name, onClick:()=>toggleMention(m)})))
const preferenceOptions=computed(()=>[{label:prefs.value.pinned?__('Unpin'):__('Pin conversation'),icon:'lucide-pin',onClick:()=>setPreference('pinned')},{label:prefs.value.muted?__('Unmute'):__('Mute conversation'),icon:'lucide-bell-off',onClick:()=>setPreference('muted')}])
const reactionLabels={like:'👍',heart:'❤️',laugh:'😄',celebrate:'🎉',acknowledge:'✅'}
function reactionLabel(key){return reactionLabels[key]||key}
function reactionOptions(row){return Object.keys(reactionLabels).map(key=>({label:reactionLabel(key),onClick:()=>react(row,key,!row.reactions?.some(r=>r.reaction===key&&r.mine))}))}
function toggleMention(person){mentionUsers.value=mentionUsers.value.some(m=>m.user===person.user)?mentionUsers.value.filter(m=>m.user!==person.user):[...mentionUsers.value,person]}
async function react(row,reaction,enabled){if(reactionBusy.value||!detail.value)return;const g=generation;reactionBusy.value=true;try{await rpc('set_reaction',{thread:selected.value,name:row.name,reaction,enabled:enabled?1:0});if(g===generation)await loadThread()}catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{reactionBusy.value=false}}
async function setPreference(field){if(preferenceBusy.value||!detail.value)return;const g=generation;preferenceBusy.value=true;try{const r=await rpc('set_preference',{thread:selected.value,field,enabled:prefs.value[field]?0:1});if(g===generation){prefs.value={...prefs.value,...r};await loadList()}}catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{preferenceBusy.value=false}}
const availableAgents=computed(()=>agents.value.filter(a=>!a.self&&[a.name,a.extension].some(v=>String(v||'').toLowerCase().includes(agentQuery.value.trim().toLowerCase()))))
const canManage=computed(()=>detail.value?.kind!=='DM'&&detail.value?.members.some(m=>m.self&&m.role==='Owner'))
let alive=true, timer, socket, generation=0, joined=null, sendAttempt=null, createAttempt=null, marked=0,listGeneration=0,searchTimer
const rpc=(method,args={})=>call('onechat.collaboration.api.'+method,args)
function atBottom(){return !scroller.value||scroller.value.scrollHeight-scroller.value.scrollTop-scroller.value.clientHeight<100}
async function markRead(){
  const thread=selected.value, seq=timeline.value.at(-1)?.sequence||0
  if(!alive||!detail.value||document.visibilityState!=='visible'||!atBottom()||seq<=marked)return
  try {await rpc('mark_read',{thread,sequence:seq});if(thread===selected.value){marked=Math.max(marked,seq);list.value=list.value.map(r=>r.name===thread&&r.activity_seq<=seq?{...r,unread:0}:r)}}catch{}
}
function onScroll(){if(atBottom())markRead()}
async function loadList(more=false){
  if(listBusy.value||!alive||!enabled.value)return
  listBusy.value=true
  const g=listGeneration
  try{const r=await rpc('list_threads',{query:query.value.trim(),view:view.value,...(more?(listNext.value||{}):{})});if(!alive||g!==listGeneration)return
    list.value=more?mergeThreadList(list.value,r.rows):r.rows;listNext.value=r.next;listError.value=''
  }catch(e){if(alive&&g===listGeneration){list.value=[];listNext.value=null;listError.value=errorMessage(e)}}finally{if(g===listGeneration)listBusy.value=false}
}
async function loadThread(more=false){
  const thread=selected.value,g= generation
  if(!thread||threadBusy.value||!enabled.value||!alive)return
  threadBusy.value=true
  const bottom=atBottom(),oldHeight=scroller.value?.scrollHeight||0,oldTop=scroller.value?.scrollTop||0
  try{
    const r=await rpc('timeline',{thread,...(more&&threadNext.value?{before:threadNext.value}:{})})
    if(!alive||g!==generation)return
    const changed=joined!==r.joined_seq
    if(changed){timeline.value=[];threadNext.value=null;marked=r.read_seq||0}
    joined=r.joined_seq
    detail.value=r.thread
    prefs.value={pinned:!!r.pinned,muted:!!r.muted}
    if(changed){replyTo.value=null;mentionUsers.value=[]}
    const oldest=timeline.value[0]?.sequence
    timeline.value=mergeActivity(timeline.value,r.rows,joined)
    if(more||changed||!oldest||oldest>= (r.rows[0]?.sequence||0))threadNext.value=r.next
    threadError.value=''
    await nextTick()
    if(g!==generation)return
    if(more&&scroller.value)scroller.value.scrollTop=oldTop+scroller.value.scrollHeight-oldHeight
    else if(bottom&&scroller.value)scroller.value.scrollTop=scroller.value.scrollHeight
    if(!more)markRead()
  }catch(e){if(alive&&g===generation){detail.value=null;timeline.value=[];threadNext.value=null;draft.value='';threadError.value=errorMessage(e)}}
  finally{if(g===generation)threadBusy.value=false}
}
function refresh(){if(document.visibilityState==='visible'){loadList();loadThread()}}
async function send(){
  const thread=selected.value, body=draft.value.trim(),g=generation
  if(!body||!detail.value||sending.value)return
  const request={thread,body,reply_to:replyTo.value?.name||null,mentions:mentionUsers.value.map(m=>m.user).sort()}
  const fingerprint=JSON.stringify(request)
  if(!sendAttempt||sendAttempt.fingerprint!==fingerprint)sendAttempt={fingerprint,request:{...request,nonce:nonce()}}
  sending.value=true
  try{await rpc('send_message',sendAttempt.request);if(!alive||g!==generation)return
    if(draft.value.trim()===body){draft.value='';replyTo.value=null;mentionUsers.value=[]}
    sendAttempt=null;await loadThread();await loadList()
  }catch(e){if(g===generation)threadError.value=errorMessage(e)}
  finally{if(g===generation)sending.value=false}
}
async function directory(){
  try{const r=await call('onechat.calling.extensions.directory');if(alive)agents.value=r.rows||[]}
  catch(e){dialogError.value=errorMessage(e)}
}
function showCreate(){creating.value=true;createKind.value='DM';chosen.value=[];groupTitle.value='';agentQuery.value='';dialogError.value='';createAttempt=null;directory()}
function selectAgent(user){if(createKind.value==='DM')chosen.value=[user];else if(chosen.value.includes(user))chosen.value=chosen.value.filter(u=>u!==user);else if(chosen.value.length<31)chosen.value=[...chosen.value,user]}
watch(createKind,()=>{chosen.value=[];createAttempt=null})
async function createConversation(){
  if(dialogBusy.value||!chosen.value.length)return
  dialogBusy.value=true;dialogError.value=''
  try{
    let row
    if(createKind.value==='DM')row=await rpc('open_dm',{user:chosen.value[0]})
    else{
      const request={participants:[...chosen.value].sort(),title:groupTitle.value.trim(),kind:createKind.value}
      const fingerprint=JSON.stringify(request)
      if(!createAttempt||createAttempt.fingerprint!==fingerprint)createAttempt={fingerprint,nonce:nonce()}
      row=await rpc('create_group',{...request,nonce:createAttempt.nonce})
    }
    if(!alive)return
    creating.value=false;await router.push({name:'InternalConversations',params:{thread:row.name}});loadList()
  }catch(e){dialogError.value=errorMessage(e)}finally{dialogBusy.value=false}
}
function showMembers(){membersOpen.value=true;agentQuery.value='';dialogError.value='';directory()}
function changeMember(user,adding){
  const thread=selected.value
  ui.confirm({title:adding?__('Add member?'):__('Remove member?'),message:adding?__('This person will gain access to new conversation activity.'):__('This person will lose access to the conversation.'),action:adding?__('Add'):__('Remove'),onConfirm:async()=>{
    if(thread!==selected.value||dialogBusy.value)return
    dialogBusy.value=true;dialogError.value=''
    try{await rpc(adding?'add_member':'remove_member',{thread,user});await loadThread();await loadList()}
    catch(e){dialogError.value=errorMessage(e)}finally{dialogBusy.value=false}
  }})
}
watch([query,view],()=>{++listGeneration;listBusy.value=false;list.value=[];listNext.value=null;clearTimeout(searchTimer);searchTimer=setTimeout(()=>loadList(),250)})
watch(selected,()=>{++generation;replyTo.value=null;mentionUsers.value=[];prefs.value={pinned:false,muted:false};detail.value=null;timeline.value=[];threadNext.value=null;threadError.value='';draft.value='';joined=null;marked=0;threadBusy.value=false;sending.value=false;sendAttempt=null;membersOpen.value=false;loadThread()})
onMounted(async()=>{
  try{const r=await rpc('status');if(!alive)return;enabled.value=r.enabled;if(enabled.value){await loadList();if(!alive)return;loadThread();socket=useSocket();socket.on('onechat_internal_activity',refresh);timer=setInterval(refresh,10000);document.addEventListener('visibilitychange',refresh)}}
  catch(e){error.value=errorMessage(e)}finally{checking.value=false}
})
onBeforeUnmount(()=>{alive=false;++generation;clearInterval(timer);clearTimeout(searchTimer);socket?.off('onechat_internal_activity',refresh);document.removeEventListener('visibilitychange',refresh)})
</script>
