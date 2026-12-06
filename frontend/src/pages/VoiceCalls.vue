<template>
  <AppHeader :title="__('WhatsApp calls')">
    <template #actions>
      <Button variant="subtle" icon-left="lucide-refresh-cw" :label="__('Refresh')" :loading="loading" @click="load()" />
    </template>
  </AppHeader>
  <div class="mx-auto flex w-full max-w-5xl flex-col gap-4 overflow-auto p-4 sm:p-6">
    <ErrorMessage :message="error || loadError" />
    <div v-if="!enabled" class="rounded-6 border border-outline-gray-2 p-4">
      <h2 class="text-base font-medium text-ink-gray-9">{{ __('Calling is not enabled') }}</h2>
      <p class="mt-1 text-sm text-ink-gray-6">{{ __('WhatsApp Calling needs a verified voice service and an explicitly enabled account. Messaging is unaffected.') }}</p>
    </div>
    <div v-if="enabled" class="flex flex-col gap-2">
      <h2 class="text-base font-medium text-ink-gray-9">{{ __('Incoming calls') }}</h2>
      <p class="text-sm text-ink-gray-5">{{ __('Staging calls and IVR team queues. Only authorized conversations are shown.') }}</p>
      <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div v-for="metric in queueMetrics" :key="metric.label" class="rounded-4 border border-outline-gray-2 p-3">
          <p class="text-xs text-ink-gray-5">{{ __(metric.label) }}</p>
          <p class="mt-1 text-xl font-semibold tabular-nums">{{ metric.value }}</p>
        </div>
      </div>
      <p class="text-xs text-ink-gray-5">{{ __('Queue metrics summarize the visible loaded calls only.') }}</p>
      <div class="flex flex-wrap items-end gap-2">
        <FormControl v-model="teamFilter" type="select" :label="__('Team')" :options="teamOptions" />
        <FormControl v-model="stateFilter" type="select" :label="__('Queue state')" :options="stateOptions" />
      </div>
      <div v-if="!filteredRows.length && !loading" class="rounded-6 border border-outline-gray-2 p-5 text-sm text-ink-gray-5">{{ __('No active calls') }}</div>
      <div v-for="row in filteredRows" :key="row.name" class="flex flex-wrap items-center gap-3 rounded-6 border border-outline-gray-2 p-3">
        <span class="flex size-9 shrink-0 items-center justify-center rounded-4 bg-surface-gray-2 text-ink-gray-7"><span class="lucide-phone-incoming size-5" aria-hidden="true" /></span>
        <div class="min-w-0 flex-1">
          <p class="truncate text-sm font-medium text-ink-gray-9">{{ row.contact }}</p>
          <p class="text-xs text-ink-gray-5">{{ row.account }}{{ row.queue_team ? ' · ' + row.queue_team : '' }} · {{ formatDateTime(row.started_at) }}</p>
          <p v-if="row.wait_seconds != null" class="text-xs text-ink-gray-5">{{ __('Waiting') }} {{ duration(row.wait_seconds) }} <span v-if="row.remaining_seconds != null">· {{ __('Offer expires in') }} {{ duration(row.remaining_seconds) }}</span> <span v-if="row.queue_source === 'Transfer'">· {{ __('Transferred call') }}</span></p>
        </div>
        <Badge v-if="row.queue_user" theme="blue">{{ __('Direct call') }}</Badge>
        <Badge>{{ __(row.status) }}</Badge>
        <Badge v-if="row.reservation_state === 'reserved' || row.reservation_state === 'yours'" theme="orange">{{ row.reservation_state === 'yours' ? __('Your connection') : __('Agent connecting') }}</Badge>
        <Button v-if="['Ringing', 'Queued'].includes(row.status)" theme="green" variant="solid" icon-left="lucide-phone" :label="answerLabel(row)" :disabled="!row.can_answer || localBusy" @click="accept(row)" />
        <Button v-if="row.can_redirect" variant="subtle" icon-left="lucide-arrow-right-left" :label="__('Redirect')" :disabled="redirectBusy" @click="openRedirect(row)" />
        <Button variant="ghost" :label="__('Conversation')" :disabled="busy" @click="router.push({ name: 'Inbox', params: { contact: row.contact } })" />
      </div>
    </div>
    <Dialog v-model="redirectOpen" :options="{title:__('Redirect waiting call')}">
      <template #body-content>
        <p class="mb-3 text-sm text-ink-gray-6">{{ __('The caller stays in the original queue window. Your current call is not interrupted.') }}</p>
        <ErrorMessage :message="redirectError" />
        <FormControl v-model="redirectType" type="select" :label="__('Destination type')" :options="[{label:__('Agent'),value:'agent'},{label:__('Team'),value:'team'}]" />
        <FormControl v-model="redirectTarget" class="mt-3" type="select" :label="__('Destination')" :options="redirectOptions" />
        <Button class="mt-3 w-full" variant="solid" :label="__('Redirect call')" :disabled="!redirectTarget||redirectBusy" :loading="redirectBusy" @click="sendRedirect"/>
      </template>
    </Dialog>
    <InternalDirectory v-if="!embedded" />
    <VoiceHistoryPanel />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Badge, Button, Dialog, ErrorMessage, FormControl, call } from 'frappe-ui'
import VoiceHistoryPanel from '@/components/Inbox/VoiceHistoryPanel.vue'
import InternalDirectory from '@/components/Inbox/InternalDirectory.vue'
import { useSocket } from '@/data/socket'
import { embedded } from '@/data/embed'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import { useVoiceCall } from '@/composables/useVoiceCall'
import {useInternalCall} from '@/composables/useInternalCall'
import { errorMessage, formatDateTime } from '@/utils/format'
import {reconcileRows,accessFailure} from '@/utils/stableRefresh'
import { translate as __ } from '@/translation'

const router = useRouter()
const rows = ref([])
const enabled = ref(false)
const teamFilter = ref(''), stateFilter = ref('')
const teamOptions = computed(() => [{ label: __('All teams'), value: '' }, ...[...new Set(rows.value.map(row => row.queue_team).filter(Boolean))].sort().map(value => ({ label: value, value }))])
const stateOptions = [{ label: __('All active calls'), value: '' }, { label: __('Answerable'), value: 'answerable' }, { label: __('Waiting'), value: 'waiting' }, {label:__('Waiting for me'),value:'personal'}, { label: __('Agent connecting'), value: 'reserved' }, { label: __('Connected or held'), value: 'active' }]
const filteredRows = computed(() => rows.value.filter(row => (!teamFilter.value || row.queue_team === teamFilter.value) && (
  !stateFilter.value || (stateFilter.value === 'answerable' && row.can_answer) ||
  (stateFilter.value === 'waiting' && ['waiting', 'preparing'].includes(row.reservation_state)) ||
  (stateFilter.value === 'personal' && (row.waiting_for_you||row.can_redirect)) ||
  (stateFilter.value === 'reserved' && ['reserved', 'yours'].includes(row.reservation_state)) ||
  (stateFilter.value === 'active' && ['Connected', 'Held'].includes(row.status))
)).sort((a, b) => (b.wait_seconds ?? -1) - (a.wait_seconds ?? -1)))
function duration(value) { return Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0') }
const queueMetrics = computed(() => {
  const list = filteredRows.value
  const waiting = list.filter(row => ['waiting', 'preparing', 'reserved', 'yours'].includes(row.reservation_state))
  return [
    { label: 'Waiting', value: waiting.length },
    { label: 'Answerable', value: list.filter(row => row.can_answer).length },
    { label: 'Agent connecting', value: list.filter(row => ['reserved', 'yours'].includes(row.reservation_state)).length },
    { label: 'Longest wait', value: waiting.length ? duration(Math.max(...waiting.map(row => row.wait_seconds || 0))) : '—' },
  ]
})
function answerLabel(row) {
  if (!row.prepared) return __('Preparing')
  if (row.reservation_state === 'expired') return __('Offer expired')
  if (row.reservation_state === 'yours') return __('Your connection')
  if (row.reservation_state === 'reserved') return __('Agent connecting')
  if (row.waiting_for_you) return __('Waiting for you — busy')
  return row.can_answer ? __('Answer') : __('Waiting for offer')
}
const redirectOpen=ref(false),redirectBusy=ref(false),redirectError=ref(''),redirectType=ref('agent'),redirectTarget=ref(''),redirectName=ref(''),destinations=ref({agents:[],teams:[]})
const redirectOptions=computed(()=>[{label:__('Select destination'),value:''},...(redirectType.value==='agent'?destinations.value.agents.map(r=>({label:r.label,value:r.user})):destinations.value.teams.map(t=>({label:t,value:t})))])
watch(redirectType,()=>{redirectTarget.value=''})
async function openRedirect(row){
  if(redirectBusy.value||!row.can_redirect)return
  redirectBusy.value=true;redirectError.value='';redirectName.value=row.name
  try{const result=await call('onechat.calling.queue_redirect.choices',{name:row.name});if(!alive)return;destinations.value=result;redirectType.value='agent';redirectTarget.value='';redirectOpen.value=true}
  catch(e){error.value=errorMessage(e)}finally{redirectBusy.value=false}
}
async function sendRedirect(){
  if(!redirectTarget.value||redirectBusy.value)return
  redirectBusy.value=true;redirectError.value=''
  try{await call('onechat.calling.queue_redirect.redirect',{name:redirectName.value,target_type:redirectType.value,destination:redirectTarget.value});redirectOpen.value=false;await load()}
  catch(e){redirectError.value=errorMessage(e)}finally{redirectBusy.value=false}
}
const loading = ref(false)
const error = ref('')
const loadError = ref('')
const { active, busy, answer } = useVoiceCall()
const internal=useInternalCall()
const localBusy=computed(()=>!!(active.value||busy.value||internal.active.value||internal.busy.value))
let timer
let socket
let alive = true,requesting=false,lastOk=0
async function load(silent=false) {
  if (requesting || !alive) return
  requesting=true;if(!silent)loading.value = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (!alive) return
    rows.value = reconcileRows(rows.value,result.rows || []);lastOk=Date.now()
    if (!teamOptions.value.some(option => option.value === teamFilter.value)) teamFilter.value = ''
    loadError.value = ''
    enabled.value = result.enabled && !embedded
  } catch (err) {
    if (alive && (accessFailure(err)||!lastOk||Date.now()-lastOk>15000)) { rows.value = []; loadError.value = errorMessage(err) }
  } finally { requesting=false;loading.value = false }
}
async function accept(row) {
  if(localBusy.value||!row.can_answer)return
  error.value = ''
  try { await answer(row) } catch (err) { error.value = errorMessage(err) } finally { await load() }
}
const refresh=()=>{if(document.visibilityState==='visible')void load(true)}
onMounted(() => {
  load()
  if (!embedded) {
    socket=useSocket()
    socket.on('onechat_call_activity',refresh)
  }
  timer = setInterval(refresh, 4000)
})
onBeforeUnmount(() => { alive = false; clearInterval(timer); socket?.off('onechat_call_activity',refresh) })
</script>
