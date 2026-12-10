<template>
  <Teleport to="body">
    <div v-if="open && !minimized" class="fixed z-[61] flex max-w-[calc(100vw-2rem)] flex-col overflow-hidden rounded-xl border border-outline-gray-2 bg-surface-base shadow-xl" :class="inCall?'top-16 right-4 max-h-[min(48dvh,440px)] md:top-auto md:bottom-6 md:right-[390px] md:max-h-[calc(100dvh-2rem)]':'bottom-4 right-4 max-h-[calc(100dvh-2rem)] sm:bottom-6 sm:right-6'" role="region" :aria-label="__('Softphone')">
      <header class="flex h-12 shrink-0 items-center gap-1 border-b px-3">
        <span class="lucide-phone size-4 text-ink-gray-6" aria-hidden="true" />
        <p class="min-w-0 flex-1 truncate text-base font-medium">{{ inCall?__('In-call phonebook'):__('Softphone') }}</p>
        <Badge v-if="ownExtension" :label="ownExtension" :title="__('Your extension')" />
        <Button v-if="!inCall" variant="ghost" icon="lucide-book-user" :label="__('Phonebook')" :tooltip="__('Phonebook')" :aria-expanded="book" @click="book=!book" />
        <Button v-if="!inCall" variant="ghost" icon="lucide-minus" :label="__('Minimize')" :tooltip="__('Minimize')" @click="minimized=true" />
        <Button variant="ghost" icon="lucide-x" :label="__('Close dialer')" @click="close" />
      </header>
      <div class="flex min-h-0 flex-1 overflow-auto">
        <section v-if="!inCall" class="w-[292px] shrink-0 p-4" :class="book?'hidden md:block':''">
          <div v-if="ownAgent" class="mb-3 flex items-center justify-between gap-2 rounded-6 bg-surface-gray-2 p-2">
            <div class="min-w-0"><p class="text-xs font-medium">{{ __('Do not disturb') }}</p><p class="text-2xs text-ink-gray-5">{{ __('Incoming internal calls only') }}</p></div>
            <Button size="sm" :variant="ownAgent.internal_dnd?'solid':'subtle'" :label="ownAgent.internal_dnd?__('On'):__('Off')" :aria-pressed="!!ownAgent.internal_dnd" :loading="dndBusy" @click="toggleDnd"/>
          </div>
          <div class="mb-3 flex items-center justify-between gap-2">
            <span class="text-xs text-ink-gray-5">{{ selectedExternal?__('External contact'):__('Internal extension') }}</span>
            <Button v-if="selectedExternal" size="sm" variant="ghost" icon="lucide-x" :label="__('Clear contact')" @click="selectedExternal=null;number=''" />
          </div>
          <ErrorMessage :message="error" />
          <div v-if="selectedExternal" class="flex items-center gap-2 rounded-6 border p-3">
            <Avatar :label="selectedExternal.label" size="lg" />
            <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ selectedExternal.label }}</p><p class="truncate text-xs text-ink-gray-5">{{ selectedExternal.number||selectedExternal.username||selectedExternal.channel }}</p></div>
          </div>
          <div v-else>
            <div class="mb-3 flex items-center gap-1">
              <input :value="number" inputmode="numeric" autocomplete="off" :aria-label="__('Extension number')" :placeholder="__('Extension')" class="min-w-0 flex-1 rounded-6 border border-outline-gray-2 bg-surface-base px-2 py-3 text-center text-2xl tabular-nums text-ink-gray-9" @input="number=normalizeExtension($event.target.value);$event.target.value=number" />
              <Button variant="ghost" icon="lucide-delete" :label="__('Delete last digit')" :disabled="!number" @click="number=number.slice(0,-1)" />
            </div>
            <div class="grid grid-cols-3 gap-2">
              <Button v-for="digit in digits" :key="digit" size="xl" variant="subtle" class="!h-12 !rounded-6 !text-xl tabular-nums" :label="digit" :disabled="number.length>=4" @click="number=normalizeExtension(number+digit)" />
              <Button variant="ghost" :label="__('Clear')" :disabled="!number" @click="number=''" />
              <Button variant="subtle" size="xl" class="!h-12 !rounded-6 !text-xl" label="0" :disabled="number.length>=4" @click="number=normalizeExtension(number+'0')" />
              <Button variant="ghost" icon="lucide-delete" :label="__('Backspace')" :disabled="!number" @click="number=number.slice(0,-1)" />
            </div>
            <div v-if="target" class="mt-3 flex items-center gap-2 rounded-6 border p-2">
              <Avatar :label="target.name" size="md"/>
              <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ target.name }} <span v-if="target.self">({{ __('You') }})</span></p><p class="text-xs text-ink-gray-5">{{ __(presenceDetail(target)) }}</p></div>
            </div>
            <p v-else-if="number.length===4&&!loading" class="mt-2 text-xs text-ink-gray-5">{{ __('No matching extension') }}</p>
          </div>
          <Button class="mt-4 w-full !h-10 !rounded-6" variant="solid" theme="green" icon-left="lucide-phone" :label="selectedExternal?__('Check permission / call'):__('Call')" :disabled="!canDial" :loading="internal.busy.value" @click="dial" />
          <p class="mt-2 text-center text-xs text-ink-gray-5">{{ selectedExternal?__(selectedExternal.channel==='WhatsApp'?'Check calling permission before placing a call.':'Calling is not supported for this channel.'):target&&presenceMessage(target)?__(presenceMessage(target)):internal.checking.value?__('Checking calling availability…'):__(readinessLabel(internal.reason.value)) }}</p>
          <Button v-if="!selectedExternal&&!internal.enabled.value" class="mt-1 w-full" variant="ghost" size="sm" icon-left="lucide-refresh-cw" :label="__('Recheck internal calling')" :loading="internal.checking.value" @click="internal.status()" />
          <Button v-if="selectedExternal||(collaborationReady&&target&&!target.self)" class="mt-2 w-full" variant="subtle" icon-left="lucide-message-circle" :label="__('Open conversation')" :loading="opening" @click="openConversation" />
        </section>
        <Transition name="book">
          <aside v-if="book||inCall" class="flex w-[min(340px,calc(100vw-2rem))] shrink-0 flex-col gap-2 border-l p-3" :aria-label="__('Phonebook')">
            <div class="flex items-center gap-1">
              <Button v-if="!inCall" class="md:hidden" variant="ghost" icon="lucide-arrow-left" :label="__('Back to dial pad')" @click="book=false" />
              <p class="flex-1 text-sm font-medium">{{ __('Phonebook') }}</p>
              <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh')" :loading="loading||externalBusy" @click="refreshBook" />
            </div>
            <div class="grid grid-cols-2 gap-1 rounded-6 bg-surface-gray-2 p-1">
              <Button v-for="tab in ['Internal','External']" :key="tab" :label="__(tab)" :variant="mode===tab?'subtle':'ghost'" :aria-pressed="mode===tab" @click="mode=tab" />
            </div>
            <div v-if="mode==='Internal'&&conference.enabled.value&&!inCall" class="flex items-center justify-between gap-2">
              <Button size="sm" variant="subtle" icon-left="lucide-users" :label="conferenceSelecting?__('Cancel selection'):__('New conference')" @click="toggleConferenceMode"/>
              <span v-if="conferenceSelecting" class="text-xs text-ink-gray-5">{{ conferenceSelected.length }} / 3</span>
            </div>
            <div v-if="mode==='Internal'&&conferenceSelecting" class="space-y-2 rounded-md bg-surface-gray-2 p-2">
              <p class="text-xs text-ink-gray-6">{{ __('Select two or three agents. A private group will be created for the conference history.') }}</p>
              <div class="flex flex-wrap gap-1"><Button v-for="u in conferenceSelected" :key="u" size="sm" variant="subtle" icon-right="lucide-x" :label="rows.find(r=>r.user===u)?.name||u" @click="selectConference(u)"/></div>
              <Button class="w-full" theme="green" variant="solid" icon-left="lucide-phone" :label="__('Start conference')" :disabled="conferenceSelected.length<2||conferenceSelected.some(u=>!canConferenceAgent(rows.find(r=>r.user===u)))" :loading="conference.busy.value" @click="startConference"/>
            </div>
            <p v-if="mode==='Internal'&&conference.active.value?.host" class="text-xs text-ink-gray-6">{{ __('Invite available members of this conference conversation.') }}</p>
            <FormControl v-model="query" type="search" :placeholder="mode==='Internal'?__('Name or extension'):__('Name or number')" maxlength="100"/>
            <ErrorMessage :message="mode==='Internal'?error:externalError" />
            <div class="min-h-32 max-h-[min(360px,50dvh)] overflow-auto">
              <template v-if="mode==='Internal'">
                <div v-for="row in internalRows" :key="row.user" class="flex items-center gap-2 rounded-6 p-2 hover:bg-surface-gray-2">
                  <button type="button" class="flex min-w-0 flex-1 items-center gap-2 text-left" :disabled="inCall||row.self||(conferenceSelecting&&!canConferenceAgent(row))" @click="conferenceSelecting?selectConference(row.user):selectInternal(row)">
                    <Avatar :label="row.name" size="md"/>
                    <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ row.name }} <span v-if="row.self">({{ __('You') }})</span></p><p class="flex items-center gap-1 text-xs text-ink-gray-5"><span class="size-1.5 rounded-full" :class="callPresence(row)==='Available'?'bg-surface-green-5':callPresence(row)==='Busy'?'bg-red-500':'bg-surface-gray-5'" />{{ __(presenceDetail(row)) }} · {{ row.extension }}</p><p v-if="participantLabel(row,internal.active.value)" class="truncate text-xs text-ink-gray-6">{{ __(participantLabel(row,internal.active.value)) }}</p></div>
                  </button>
                  <Button v-if="conferenceSelecting&&!inCall" variant="ghost" :icon="conferenceSelected.includes(row.user)?'lucide-check-square':'lucide-square'" :label="__('Select conference participant')" :aria-pressed="conferenceSelected.includes(row.user)" :disabled="row.self||!canConferenceAgent(row)||(!conferenceSelected.includes(row.user)&&conferenceSelected.length>=3)" @click="selectConference(row.user)"/>
                  <Button v-else-if="conference.active.value?.host&&conferenceRoster.includes(row.user)" variant="ghost" icon="lucide-user-plus" :label="__('Invite to conference')" :disabled="conference.busy.value||!canConferenceAgent(row)" @click="inviteConference(row.user)"/>
                  <Button v-else-if="!inCall || internal.canStartAfterExternal() || internal.canStartAfterInternal()" variant="ghost" icon="lucide-phone" :label="inCall?__('Hold and call agent'):internal.enabled.value?__('Call agent'):__('Select extension to dial')" :disabled="row.self||!canCallAgent(row)||(inCall&&row.call_presence!=='Available')" :tooltip="__(presenceMessage(row)||'Call agent')" @click="dialAgent(row)" />
                </div>
                <p v-if="!internalRows.length&&!loading" class="p-3 text-sm text-ink-gray-5">{{ __('No matching agents') }}</p>
              </template>
              <template v-else>
                <div v-for="row in externalRows" :key="row.name" class="flex items-center gap-2 rounded-6 p-2 hover:bg-surface-gray-2">
                  <button type="button" class="flex min-w-0 flex-1 items-center gap-2 text-left" :disabled="inCall" @click="selectExternal(row)">
                    <Avatar :label="row.label" size="md"/>
                    <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ row.label }}</p><p class="truncate text-xs text-ink-gray-5">{{ row.number||row.username||__('No phone number') }} · {{ row.channel }}</p></div>
                  </button>
                  <Button v-if="!inCall || internal.canPair()" variant="ghost" icon="lucide-phone" :label="__('Select contact to dial')" @click="dialExternal(row)" />
                </div>
                <p v-if="!externalRows.length&&!externalBusy" class="p-3 text-sm text-ink-gray-5">{{ __('No matching contacts') }}</p>
                <Button v-if="externalNext!==null" class="w-full" variant="ghost" :label="__('Load more')" :loading="externalBusy" @click="loadExternal(true)" />
              </template>
            </div>
          </aside>
        </Transition>
      </div>
    </div>
    <button v-if="open&&minimized&&!inCall" type="button" class="fixed bottom-4 right-4 z-[55] flex items-center gap-2 rounded-full border border-outline-gray-2 bg-surface-base px-4 py-3 text-sm font-medium text-ink-gray-9 shadow-lg sm:bottom-6 sm:right-6" @click="minimized=false" :aria-label="__('Restore softphone')">
      <span class="lucide-phone size-4" aria-hidden="true"/>{{ __('Softphone') }}<span v-if="number" class="tabular-nums text-ink-gray-5">{{ number }}</span><span class="lucide-chevron-up size-4" aria-hidden="true"/>
    </button>
  </Teleport>
  <OutboundPermission v-if="selectedExternal?.channel==='WhatsApp'" ref="permissionDialog" :contact="selectedExternal.name" :title="selectedExternal.label" hide-trigger/>
</template>
<script setup>
import {computed,ref,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import OutboundPermission from '@/components/Inbox/OutboundPermission.vue'
import {useRouter} from 'vue-router'
import {useInternalCall} from '@/composables/useInternalCall'
import {useConferenceCall} from '@/composables/useConferenceCall'
import {toggleConferenceSelection} from '@/utils/conferenceAudio'
import {useHandsetCall} from '@/composables/useHandsetCall'
import {useVoiceCall} from '@/composables/useVoiceCall'
import {useOutboundCall} from '@/composables/useOutboundCall'
import {useSocket} from '@/data/socket'
import {Avatar,Badge,Button,ErrorMessage,FormControl,call} from 'frappe-ui'
import {exactExtension,normalizeExtension} from '@/utils/extensionDialer'
import {readinessLabel} from '@/utils/internalCallReadiness'
import {callPresence,canCallAgent,presenceMessage,participantLabel,presenceDetail} from '@/utils/callPresence'
import {reconcileRows,accessFailure} from '@/utils/stableRefresh'
import {errorMessage} from '@/utils/format'
import {translate as __} from '@/translation'
const open=defineModel('open',{type:Boolean,default:false})
const router=useRouter(),internal=useInternalCall(),external=useVoiceCall(),outbound=useOutboundCall()
const digits=['1','2','3','4','5','6','7','8','9']
const number=ref(''), rows=ref([]), loading=ref(false), error=ref(''), minimized=ref(false),book=ref(false),mode=ref('Internal'),query=ref('')
const collaborationReady=ref(false),opening=ref(false),selectedExternal=ref(null)
const externalRows=ref([]),externalNext=ref(null),externalBusy=ref(false),externalError=ref('')
const handset=useHandsetCall(),conference=useConferenceCall()
const conferenceSelecting=ref(false),conferenceSelected=ref([]),conferenceRoster=ref([])
function toggleConferenceMode(){conferenceSelecting.value=!conferenceSelecting.value;conferenceSelected.value=[];error.value=''}
function canConferenceAgent(row){return canCallAgent(row)&&callPresence(row)==='Available'}
function selectConference(user){conferenceSelected.value=toggleConferenceSelection(conferenceSelected.value,user,canConferenceAgent(rows.value.find(r=>r.user===user)))}
async function startConference(){
 if(inCall.value||conferenceSelected.value.length<2)return
 if(await conference.startFromDirectory([...conferenceSelected.value])){
  const thread=conference.active.value?.thread;close();if(thread)router.push({name:'InternalConversations',params:{thread}})
 }else error.value=conference.error.value
}
let rosterGeneration=0
async function refreshConferenceRoster(){
 const g=++rosterGeneration
 if(!open.value||!conference.active.value?.host||conference.active.value.status!=='Connected'){conferenceRoster.value=[];return}
 try{const r=await conference.roster();if(g===rosterGeneration&&open.value)conferenceRoster.value=r.map(p=>p.user)}
 catch{if(g===rosterGeneration)conferenceRoster.value=[]}
}
async function inviteConference(user){
 if(!conferenceRoster.value.includes(user))return
 if(await conference.invite(user))await refreshConferenceRoster();else error.value=conference.error.value
}
watch([open,()=>conference.active.value?.name,()=>conference.active.value?.status,()=>conference.active.value?.participants.map(p=>p.user+':'+p.status).join(',')],refreshConferenceRoster)

const inCall=computed(()=>!!(conference.active.value||conference.busy.value||handset.active.value||internal.active.value||internal.busy.value||external.active.value||external.busy.value||outbound.active.value||outbound.busy.value))
const ownAgent=computed(()=>rows.value.find(r=>r.self))
const ownExtension=computed(()=>ownAgent.value?.extension)
const dndBusy=ref(false)
let presenceTimer,socket
function refreshPresence(){if(open.value&&!minimized.value&&mode.value==='Internal'&&document.visibilityState==='visible')void load(true)}
const target=computed(()=>exactExtension(rows.value,number.value))
const permissionDialog=ref(null)
const canDial=computed(()=>!inCall.value&&(selectedExternal.value?selectedExternal.value.channel==='WhatsApp':internal.enabled.value&&!internal.busy.value&&canCallAgent(target.value)))
async function dial(){if(!canDial.value)return;if(selectedExternal.value){await nextTick();permissionDialog.value?.show();return}await internal.start(target.value.extension);if(internal.active.value){close();router.push({name:'InternalConversations',params:{thread:internal.active.value.thread}})}else error.value=internal.error.value}
const internalRows=computed(()=>rows.value.filter(r=>r.extension&&[r.name,r.extension].some(v=>String(v||'').toLowerCase().includes(query.value.trim().toLowerCase()))))
let generation=0,extGeneration=0,timer,loadingRequest=null,lastDirectoryOk=0
async function load(silent=false){
  if(loadingRequest!==null||dndBusy.value)return
  const g=++generation;loadingRequest=g;if(!silent){loading.value=true;error.value=''}
  try{const r=await call('onechat.calling.extensions.directory');if(g!==generation||!open.value)return;rows.value=reconcileRows(rows.value,r.rows||[],'user');lastDirectoryOk=Date.now()
    if(!silent)try{const s=await call('onechat.collaboration.api.status');if(g===generation)collaborationReady.value=!!s.enabled}catch{}
  }catch(e){if(g===generation){if(accessFailure(e)||!lastDirectoryOk||Date.now()-lastDirectoryOk>60000)rows.value=[];if(!silent)error.value=errorMessage(e)}}finally{if(loadingRequest===g)loadingRequest=null;if(g===generation)loading.value=false}
}
async function toggleDnd(){
  if(!ownAgent.value||dndBusy.value||loadingRequest!==null)return
  const g=generation;dndBusy.value=true;error.value=''
  try{const r=await call('onechat.calling.extensions.set_internal_dnd',{enabled:ownAgent.value.internal_dnd?0:1});if(g===generation&&open.value&&ownAgent.value)ownAgent.value.internal_dnd=!!r.internal_dnd}catch(e){if(g===generation)error.value=errorMessage(e)}
  finally{dndBusy.value=false;if(g===generation&&open.value)void load(true)}
}
async function loadExternal(more=false){
  if(externalBusy.value||!open.value||!book.value||mode.value!=='External')return
  const g=extGeneration;externalBusy.value=true;externalError.value=''
  try{const r=await call('onechat.calling.phonebook.external',{search:query.value.trim(),start:more?externalNext.value:0})
    if(g!==extGeneration||!open.value)return
    externalRows.value=more?[...new Map([...externalRows.value,...r.rows].map(row=>[row.name,row])).values()]:r.rows;externalNext.value=r.next
  }catch(e){if(g===extGeneration){externalError.value=errorMessage(e);externalRows.value=[];externalNext.value=null}}
  finally{if(g===extGeneration)externalBusy.value=false}
}
function refreshBook(){if(mode.value==='Internal')load();else{++extGeneration;externalBusy.value=false;loadExternal()}}
async function dialAgent(row){if(inCall.value&&internal.canStartAfterInternal()&&row.call_presence==='Available'){if(await internal.startAfterInternal(String(row.extension)))close();else error.value=internal.error.value||'Second call was not confirmed.';return}if(inCall.value&&internal.canStartAfterExternal()&&canCallAgent(row)){if(await internal.startAfterExternal(String(row.extension)))close();else error.value=internal.error.value;return}selectInternal(row);if(internal.enabled.value&&canDial.value)dial()}
function selectInternal(row){if(row.self||inCall.value)return;selectedExternal.value=null;number.value=String(row.extension);if(window.innerWidth<768)book.value=false}
async function dialExternal(row){if(inCall.value&&internal.canPair()){selectedExternal.value=row;await nextTick();permissionDialog.value?.show();return}selectExternal(row)}
function selectExternal(row){if(inCall.value)return;selectedExternal.value=row;number.value='';if(window.innerWidth<768)book.value=false}
async function openConversation(){
  if(opening.value)return
  if(selectedExternal.value){minimized.value=true;router.push({name:'Inbox',params:{contact:selectedExternal.value.name}});return}
  if(!target.value||target.value.self)return
  const g=generation;opening.value=true
  try{const r=await call('onechat.collaboration.api.open_dm',{user:target.value.user});if(g===generation&&open.value){minimized.value=true;router.push({name:'InternalConversations',params:{thread:r.name}})}}catch(e){if(g===generation)error.value=errorMessage(e)}finally{opening.value=false}
}
function close(){open.value=false}
watch([book,mode,query],()=>{++extGeneration;externalBusy.value=false;externalRows.value=[];externalNext.value=null;clearTimeout(timer);if(book.value&&mode.value==='External')timer=setTimeout(()=>loadExternal(),250)})
watch(open,v=>{clearInterval(presenceTimer);if(v){minimized.value=false;if(inCall.value)book.value=true;load();void conference.status();void internal.status();presenceTimer=setInterval(refreshPresence,5000)}else{conferenceSelecting.value=false;conferenceSelected.value=[];conferenceRoster.value=[];++generation;++extGeneration;loadingRequest=null;lastDirectoryOk=0;clearTimeout(timer);number.value='';selectedExternal.value=null;book.value=false;query.value='';mode.value='Internal';rows.value=[];externalRows.value=[];loading.value=false;externalBusy.value=false;minimized.value=false;error.value='';collaborationReady.value=false}})
watch(mode,v=>{if(v!=='Internal'){conferenceSelecting.value=false;conferenceSelected.value=[]}})
watch(inCall,v=>{if(v){conferenceSelecting.value=false;conferenceSelected.value=[];if(open.value)book.value=true;minimized.value=false}else if(open.value){book.value=false}})
onMounted(()=>{socket=useSocket();socket.on('onechat_internal_call',refreshPresence);socket.on('onechat_call_activity',refreshPresence);socket.on('connect',refreshPresence)})
onBeforeUnmount(()=>{socket?.off('onechat_internal_call',refreshPresence);socket?.off('onechat_call_activity',refreshPresence);socket?.off('connect',refreshPresence);++generation;++extGeneration;clearTimeout(timer);clearInterval(presenceTimer)})
</script>
<style scoped>
.book-enter-active,.book-leave-active{transition:opacity .16s ease,transform .16s ease}
.book-enter-from,.book-leave-to{opacity:0;transform:translateX(12px)}
@media(prefers-reduced-motion:reduce){.book-enter-active,.book-leave-active{transition:none}}
</style>
