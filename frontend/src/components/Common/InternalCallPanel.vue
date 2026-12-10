<template>
  <Teleport to="body">
    <section v-if="incoming&&!active" class="fixed bottom-24 right-4 z-[56] flex max-w-[calc(100vw-2rem)] items-center gap-2 rounded-xl border bg-surface-base p-3 shadow-xl" role="status">
      <span class="lucide-phone-incoming size-5 text-ink-green-3"/>
      <div class="min-w-0 flex-1"><p class="text-sm font-medium">{{ incoming.waiting?__('Waiting internal call'):__('Incoming internal call') }}</p><p class="truncate text-xs text-ink-gray-6">{{ incoming.peer_name }}</p><p v-if="incoming.waiting" class="text-xs text-ink-gray-5">{{ __('Waiting') }} · {{ waitingSeconds }}s</p><ErrorMessage :message="error"/></div>
      <Button theme="green" variant="solid" :label="api.canAnswerWaiting()?__('Hold and answer'):__('Answer')" :loading="busy||api.pairBusy.value" @click="api.canAnswerWaiting()?api.holdAndAccept():accept()"/>
      <Button theme="red" variant="subtle" :label="__('Decline')" :disabled="busy" @click="reject"/>
    </section>
  </Teleport>
  <Teleport to="body" :disabled="docked">
    <section v-if="active" class="onechat-docked-call fixed bottom-4 right-4 z-[60] w-[min(330px,calc(100vw-2rem))] rounded-xl border bg-surface-base p-3 shadow-xl" :aria-label="__('Internal voice call')">
      <div class="flex items-center gap-2"><span class="lucide-phone-call size-5 text-ink-green-3"/><div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ active.peer_name }}</p><p class="text-xs text-ink-gray-5">{{ transferring ? __('Transferring') : held ? __('On hold') : __(active.status) }}<span v-if="active.status==='Connected'"> · {{ elapsedLabel(elapsed) }}</span></p></div><Button variant="ghost" :icon="expanded?'lucide-minus':'lucide-chevron-up'" :label="expanded?__('Minimize'):__('Expand')" @click="expanded=!expanded"/></div>
      <ErrorMessage :message="error"/>
      <p v-if="held && !transferring" class="mt-2 text-sm text-ink-gray-6" role="status">{{ selfHeld && active.peer_held ? __('Both agents have paused this call.') : selfHeld ? __('You have paused this call.') : __('The other agent has paused this call.') }}</p>
      <ErrorMessage :message="holdError ? __(holdError) : active.anchor_confirmed===false&&!transferring?__('Server media state unconfirmed; audio paused.'):''"/>
      <Button v-if="holdError && holdIntent!==null && !transferring" class="mt-1" variant="subtle" :label="holdIntent?__('Retry hold'):__('Retry resume')" :loading="holdBusy" @click="api.retryHold()"/>
      <div v-if="expanded && active.status==='Connected' && !transferring" class="mt-2 flex flex-wrap gap-2"><Button variant="subtle" :icon-left="muted?'lucide-mic-off':'lucide-mic'" :label="muted?__('Unmute'):__('Mute')" :disabled="active.status!=='Connected'" @click="toggleMute"/><Button variant="subtle" :icon-left="selfHeld?'lucide-play':'lucide-pause'" :label="selfHeld?__('Resume'):__('Hold')" :loading="holdBusy" :disabled="active.status!=='Connected'||['Commit','Adopt','Closing'].includes(active.internal_transfer?.status)" @click="toggleHold"/><Button variant="subtle" icon-left="lucide-book-user" :label="__('Phonebook')" @click="ui.dialerDialog=!ui.dialerDialog"/><Button variant="subtle" icon-left="lucide-list-ordered" :label="__('Call queue')" @click="router.push({name:'VoiceCalls',query:{queue:'personal'}})"/><Button variant="subtle" :label="__('Conversation')" @click="router.push({name:'InternalConversations',params:{thread:active.thread}})"/></div>
      <Button v-if="api.canSwapPair()" class="mt-2" variant="subtle" icon-left="lucide-arrow-right-left" :label="__('Switch calls')" :loading="api.pairBusy.value" @click="api.swapPair()"/>
      <Button v-if="api.canStartInternalTransfer()" class="mt-2 w-full" variant="solid" icon-left="lucide-phone-forwarded" :label="__('Transfer held call to this agent')" :loading="api.pairBusy.value" @click="api.startInternalTransfer()"/>
      <Button v-if="api.canConvertConference() && expanded" class="mt-2 w-full" variant="subtle" icon-left="lucide-users" :label="__('Add people to call')" :loading="api.pairBusy.value" @click="openConferenceRoster"/>
      <div v-if="active.conference_conversion" class="mt-2 space-y-2 rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3" role="status" aria-live="polite">
        <div class="flex items-center gap-2 text-sm font-medium"><span class="lucide-users size-4"/>{{ __('Conference request') }}</div>
        <p class="text-sm" v-if="active.conference_conversion.status==='Offered'">{{ active.conference_conversion.role==='host'?__('Waiting for the other agent to agree to a conference.'):__('Allow these agents to join a new private conference?') }}</p>
        <p class="text-xs text-ink-gray-6" v-if="active.conference_conversion.invitees?.length">{{ active.conference_conversion.invitees.join(', ') }}</p>
        <p v-if="active.conference_conversion.status!=='Offered'" class="text-xs text-ink-gray-5">{{ __('Preparing conference. Audio remains paused until confirmed.') }}</p>
        <div v-else class="flex flex-wrap gap-2">
          <Button v-if="active.conference_conversion.role==='peer'" theme="green" variant="solid" :label="__('Agree and join')" :loading="api.pairBusy.value" @click="api.respondConferenceConversion(true)"/>
          <Button variant="subtle" :label="active.conference_conversion.role==='host'?__('Cancel request'):__('Decline')" :disabled="api.pairBusy.value" @click="api.respondConferenceConversion(false)"/>
        </div>
      </div>
      <div v-if="active.internal_transfer" class="mt-2 space-y-2 rounded-lg border border-outline-gray-2 bg-surface-gray-1 p-3" role="status" aria-live="polite">
        <div class="flex items-center gap-2 text-sm font-medium"><span class="lucide-phone-forwarded size-4" aria-hidden="true"/>{{ __('Internal transfer') }}<span v-if="active.internal_transfer.status==='Offered' && transferSeconds>0" class="ml-auto text-xs tabular-nums text-ink-gray-5">{{ transferSeconds }}s</span></div>
        <p v-if="active.internal_transfer.role==='source'" class="text-sm">{{ __('Both agents must accept before you leave the call.') }}</p>
        <p v-else class="text-sm">{{ __('Continue this call with') }} {{ active.internal_transfer.peer_name }}?</p>
        <p v-if="active.internal_transfer.status!=='Offered'" class="text-xs text-ink-gray-5">{{ __('Connecting the two agents. Audio stays paused until the transfer is confirmed.') }}</p>
        <p v-else-if="active.internal_transfer.accepted" class="text-xs text-ink-gray-5">{{ __('Accepted; waiting for the other agent.') }}</p>
        <div v-if="active.internal_transfer.status==='Offered'" class="flex flex-wrap gap-2">
          <Button v-if="active.internal_transfer.role!=='source'&&!active.internal_transfer.accepted" theme="green" variant="solid" :label="__('Accept transfer')" :loading="api.pairBusy.value" @click="api.acceptInternalTransfer()"/>
          <Button variant="subtle" :label="active.internal_transfer.role==='source'?__('Cancel transfer'):__('Decline')" :disabled="api.pairBusy.value" @click="api.cancelInternalTransfer()"/>
        </div>
      </div>
      <div v-if="api.attendedOffer.value" class="mt-2 space-y-2 rounded-4 border p-2">
        <p class="text-sm font-medium">{{ __('Your colleague wants to transfer a customer call to you.') }}</p>
        <div class="flex gap-2"><Button theme="green" variant="solid" :label="__('Accept transfer')" :loading="api.pairBusy.value" @click="api.acceptAttended()"/><Button variant="subtle" :label="__('Decline')" :disabled="api.pairBusy.value" @click="api.declineAttended()"/></div>
      </div>
      <audio ref="audio" autoplay playsinline class="hidden"/>
      <Button v-if="expanded && playbackBlocked && !held" class="mt-2 w-full" variant="subtle" :label="__('Play remote audio')" @click="playAudio"/>
      <details v-if="expanded && active.status==='Connected' && !transferring" class="mt-2 text-xs text-ink-gray-6"><summary class="cursor-pointer">{{ __('Audio devices') }}</summary><div class="mt-2">
        <label :for="props.secondary?'internal-call-mic-2':'internal-call-mic'" class="block text-xs text-ink-gray-6">{{ __('Microphone') }}</label>
        <select :id="props.secondary?'internal-call-mic-2':'internal-call-mic'" class="mt-1 w-full rounded border bg-surface-base px-2 py-1 text-sm" :value="microphone" :disabled="switching || !microphones.length" @change="api.selectMicrophone($event.target.value)">
          <option v-if="!microphones.some(d=>d.id===microphone)" value="" disabled>{{ __('Current microphone') }}</option>
          <option v-for="d in microphones" :key="d.id" :value="d.id">{{ d.label }}</option>
        </select>
        <ErrorMessage :message="mediaError ? __(mediaError) : ''"/>
      </div>
      <div v-if="expanded && active.status==='Connected' && supportsOutput && speakers.length" class="mt-2">
        <label :for="props.secondary?'internal-call-speaker-2':'internal-call-speaker'" class="block text-xs text-ink-gray-6">{{ __('Speaker') }}</label>
        <select :id="props.secondary?'internal-call-speaker-2':'internal-call-speaker'" class="mt-1 w-full rounded border bg-surface-base px-2 py-1 text-sm" :value="speaker" :disabled="outputBusy" @change="changeSpeaker($event.target.value)">
          <option value="">{{ __('System default') }}</option>
          <option v-for="d in speakers" :key="d.id" :value="d.id">{{ d.label }}</option>
        </select>
        <ErrorMessage :message="outputError ? __(outputError) : ''"/>
      </div>
      </details>
      <details v-if="expanded && active.status==='Connected' && !transferring" class="mt-2 text-xs text-ink-gray-6">
        <summary class="cursor-pointer">{{ __('Incoming audio diagnostics') }}</summary>
        <p class="mt-1">{{ __('Jitter') }}: {{ quality?.jitter == null ? __('Not available') : quality.jitter + ' ms' }}</p>
        <p>{{ __('Recent packet loss') }}: {{ quality?.loss == null ? __('Not available') : quality.loss + '%' }}</p>
        <p>{{ __('Browser measurements, not an audio quality guarantee.') }}</p>
      </details>

      <Button class="mt-2 w-full" theme="red" variant="solid" icon-left="lucide-phone-off" :label="transferring?__('Transfer in progress'):__('End call')" :disabled="transferring" @click="end"/>
    </section>
  </Teleport>
  <ResponsiveDialog v-model:open="conferenceRosterOpen" :title="__('Add people to call')" size="sm">
    <div class="space-y-3">
      <p class="text-sm text-ink-gray-6">{{ __('Select up to two available agents. Your current call partner must agree before the conference starts.') }}</p>
      <FormControl v-model="conferenceQuery" type="search" :placeholder="__('Find agent')"/>
      <div class="max-h-64 space-y-1 overflow-auto">
        <button v-for="person in conferenceOptions" :key="person.user" type="button" class="flex w-full items-center gap-2 rounded-md border border-outline-gray-2 p-2 text-left text-sm" :aria-pressed="conferenceSelected.includes(person.user)" :disabled="!conferenceSelected.includes(person.user)&&conferenceSelected.length>=2" @click="toggleConferenceAgent(person.user)">
          <span :class="conferenceSelected.includes(person.user)?'lucide-check-square':'lucide-square'" class="size-4"/><span class="flex-1 truncate">{{ person.name }}</span><span class="text-xs text-ink-gray-5">{{ person.extension }}</span>
        </button>
        <p v-if="!conferenceOptions.length&&!conferenceLoading" class="py-3 text-center text-sm text-ink-gray-5">{{ __('No available agents') }}</p>
      </div>
      <ErrorMessage :message="conferenceRosterError"/>
      <Button class="w-full" variant="solid" :label="__('Request conference')" :disabled="!conferenceSelected.length||conferenceLoading" :loading="api.pairBusy.value" @click="submitConference"/>
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import {ref,computed,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {useRouter} from 'vue-router'
import {useUI} from '@/stores/ui'
import {Button,ErrorMessage,FormControl,call} from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import {useInternalCallSlot} from '@/composables/useInternalCall'
import {useSocket} from '@/data/socket'
import {ringIncoming} from '@/data/notifications'
import {elapsedLabel,selectAudioOutput} from '@/utils/internalMediaControls'
import {translate as __} from '@/translation'
const props=defineProps({docked:Boolean,secondary:Boolean})
const router=useRouter(),api=useInternalCallSlot(props.secondary),ui=useUI()
const {incoming,active,busy,muted,remote,error,accept,reject,end,toggleMute,microphones,microphone,speakers,quality,switching,mediaError,elapsed,toggleHold,holdBusy,holdError,holdIntent,held,selfHeld,transferring}=api
const conferenceRosterOpen=ref(false),conferenceQuery=ref(''),conferenceRows=ref([]),conferenceSelected=ref([]),conferenceLoading=ref(false),conferenceRosterError=ref('')
const conferenceOptions=computed(()=>conferenceRows.value.filter(r=>!r.self&&r.extension&&r.call_presence==='Available'&&r.user!==active.value?.caller&&r.user!==active.value?.callee&&(!conferenceQuery.value||[r.name,r.extension].some(v=>String(v||'').toLowerCase().includes(conferenceQuery.value.toLowerCase())))))
async function openConferenceRoster(){
 conferenceRosterOpen.value=true;conferenceLoading.value=true;conferenceQuery.value='';conferenceSelected.value=[];conferenceRows.value=[];conferenceRosterError.value=''
 try{conferenceRows.value=(await call('onechat.calling.extensions.directory')).rows||[]}catch{conferenceRosterError.value=__('Unable to load agents.')}finally{conferenceLoading.value=false}
}
function toggleConferenceAgent(user){if(conferenceSelected.value.includes(user))conferenceSelected.value=conferenceSelected.value.filter(u=>u!==user);else if(conferenceSelected.value.length<2)conferenceSelected.value=[...conferenceSelected.value,user]}
async function submitConference(){if(await api.startConferenceConversion([...conferenceSelected.value]))conferenceRosterOpen.value=false;else conferenceRosterError.value=error.value||__('Conference request failed.')}
const waitingSeconds=ref(0),transferSeconds=ref(0)
let transferUntil=0
watch(()=>[active.value?.internal_transfer?.name,active.value?.internal_transfer?.remaining_seconds],()=>{transferUntil=Date.now()+1000*(active.value?.internal_transfer?.remaining_seconds||0);transferSeconds.value=Math.max(0,Math.ceil((transferUntil-Date.now())/1000))})
let waitingUntil=0
watch(()=>[incoming.value?.name,incoming.value?.remaining_seconds],()=>{waitingUntil=Date.now()+1000*(incoming.value?.remaining_seconds||0);waitingSeconds.value=Math.max(0,Math.ceil((waitingUntil-Date.now())/1000))})
const audio=ref(null),expanded=ref(true),playbackBlocked=ref(false)
const speaker=ref(''),outputBusy=ref(false),outputError=ref('')
const supportsOutput=computed(()=>typeof audio.value?.setSinkId==='function')
let outputEpoch=0
watch(()=>active.value?.name,()=>{outputEpoch++;speaker.value='';outputBusy.value=false;outputError.value=''})
async function changeSpeaker(id){
 const element=audio.value
 if(!element||outputBusy.value|| (id&&!speakers.value.some(d=>d.id===id)))return
 const request=++outputEpoch
 outputBusy.value=true;outputError.value=''
 try{if(await selectAudioOutput(element,id)&&request===outputEpoch&&element===audio.value)speaker.value=id}
 catch{if(request===outputEpoch)outputError.value='Could not select speaker. Use system audio settings.'}
 finally{if(request===outputEpoch)outputBusy.value=false}
}
let socket,timer,ring,desktop,alive=true
function refresh(){api.refresh()}
function revoke(){void api.revoke()}
async function recheck(){if(await api.status(true)){if(!api.enabled.value)api.cleanup();else refresh()}}
watch(()=>incoming.value?.name,key=>{
 clearInterval(ring);desktop?.close();desktop=null
 if(key){const open=()=>router.push({name:'InternalConversations',params:{thread:incoming.value?.thread}})
 desktop=ringIncoming('internal-'+key,open,true);ring=setInterval(()=>ringIncoming('internal-'+key,open),3000)}
})
async function playAudio(){
 const element=audio.value,source=remote.value
 if(!element||!source)return
 try{await element.play();if(audio.value===element&&remote.value===source)playbackBlocked.value=false}
 catch{if(audio.value===element&&remote.value===source)playbackBlocked.value=true}
}
watch([remote,audio],async()=>{await nextTick();playbackBlocked.value=false;if(audio.value){audio.value.srcObject=remote.value;if(remote.value)void playAudio()}})
function devicesChanged(){void api.refreshDevices()}
function leaving(e){if(active.value||busy.value){e.preventDefault();e.returnValue=''}}
onMounted(async()=>{await api.status();if(!alive)return;socket=useSocket();socket.on('onechat_internal_call',refresh);socket.on('onechat_agent_access_changed',revoke);socket.on('onechat_internal_access_changed',recheck);socket.on('connect',recheck);window.addEventListener('focus',recheck);window.addEventListener('beforeunload',leaving);navigator.mediaDevices?.addEventListener?.('devicechange',devicesChanged);let n=0;timer=setInterval(()=>{waitingSeconds.value=Math.max(0,Math.ceil((waitingUntil-Date.now())/1000));transferSeconds.value=Math.max(0,Math.ceil((transferUntil-Date.now())/1000));if(active.value)api.tick();else if(++n%3===0)api.refresh()},1000);refresh()})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);clearInterval(ring);desktop?.close();socket?.off('onechat_internal_call',refresh);socket?.off('onechat_agent_access_changed',revoke);socket?.off('onechat_internal_access_changed',recheck);socket?.off('connect',recheck);window.removeEventListener('focus',recheck);window.removeEventListener('beforeunload',leaving);navigator.mediaDevices?.removeEventListener?.('devicechange',devicesChanged);api.cleanup()})
</script>
