<template>
  <div v-if="incoming && route.name !== 'VoiceCalls'" class="fixed right-4 z-[58] flex max-w-[calc(100vw-2rem)] items-center gap-3 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg" :class="waiting?'top-16':'bottom-[calc(5rem+env(safe-area-inset-bottom))] sm:bottom-6'" role="status">
    <span class="lucide-phone-incoming size-5 text-ink-green-3" aria-hidden="true" />
    <div class="min-w-0 flex-1">
      <p class="text-sm font-medium text-ink-gray-9">{{ waiting ? __('WhatsApp call waiting') : incoming.queue_user ? __('Incoming direct WhatsApp call') : __('Incoming WhatsApp call') }}</p>
      <p class="truncate text-sm text-ink-gray-7">{{ incoming.contact || __('Routed WhatsApp call') }}</p>
      <p class="text-xs text-ink-gray-5">{{ incoming.account }}<span v-if="count > 1"> · {{ count }} {{ __('waiting') }}</span></p>
      <p v-if="incoming.remaining_seconds!=null" class="text-xs text-ink-gray-5">{{ __('Offer expires in {0}s').format(incoming.remaining_seconds) }}</p>
      <p v-if="waiting" class="text-xs text-ink-gray-6">{{ canHoldAnswer(incoming) ? __('Hold the current customer before answering this caller.') : __('Your current call is protected. Answer becomes available when it ends, if the caller is still waiting.') }}</p>
      <ErrorMessage :message="error" />
    </div>
    <Button v-if="!waiting" theme="green" variant="solid" size="sm" icon-left="lucide-phone" :label="__('Answer')" @click="accept" />
    <Button v-if="waiting && canHoldAnswer(incoming)" theme="green" variant="solid" size="sm" :label="__('Hold and answer')" @click="acceptSecond" />
    <Button v-if="incoming.can_redirect" variant="subtle" size="sm" :label="__('Redirect')" @click="redirectName=incoming.name;redirectOpen=true" />
    <Button variant="subtle" size="sm" :label="__('Open calls')" @click="router.push({ name: 'VoiceCalls',query:incoming.directed_to_me?{queue:'personal'}:{} })" />
  </div>
  <QueueRedirectDialog v-model:open="redirectOpen" :row="redirectRow" @redirected="refresh"/>
</template>
<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button, ErrorMessage, call } from 'frappe-ui'
import QueueRedirectDialog from '@/components/Common/QueueRedirectDialog.vue'
import {useHandsetCall} from '@/composables/useHandsetCall'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useOutboundCall } from '@/composables/useOutboundCall'
import { useMixedCall } from '@/composables/useMixedCall'
import { useInternalCall } from '@/composables/useInternalCall'
import { waitingCalls, waitingOnly } from '@/utils/waitingCall'
import { useSocket } from '@/data/socket'
import { notifications, ringIncoming } from '@/data/notifications'
import { errorMessage } from '@/utils/format'
import {sameSnapshot,accessFailure} from '@/utils/stableRefresh'
import { translate as __ } from '@/translation'
const route = useRoute()
const router = useRouter()
const count = ref(0), incoming = ref(null), error = ref(''), queueRows=ref([])
const redirectOpen=ref(false),redirectName=ref('')
const redirectRow=computed(()=>queueRows.value.find(r=>r.name===redirectName.value))
const { active, busy, answer,canHoldAnswer:canHoldInbound,holdAndAnswer:holdInbound } = useVoiceCall()
const mixed=useMixedCall()
function canHoldAnswer(row){return !mixed.switching.value&&(canHoldInbound(row)||mixed.canHoldAnswer(row)||internal.canHoldAnswer(row))}
function holdAndAnswer(row){return internal.canHoldAnswer(row)?internal.holdAndAnswer(row):mixed.canHoldAnswer(row)?mixed.holdAndAnswer(row):holdInbound(row)}
const internal=useInternalCall(),outbound=useOutboundCall()
const handset=useHandsetCall()
const localBusy=computed(()=>!!(handset.active.value||active.value||busy.value||internal.active.value||internal.busy.value||outbound.active.value||outbound.busy.value))
const waiting=computed(()=>waitingOnly(incoming.value,localBusy.value))
let alive = true
let loading = false,lastOk=0
let timer
let socket
let ringTimer
let desktopNotice
const ringKey = computed(() => incoming.value?.name || null)
function stopRinging() {
  clearInterval(ringTimer)
  ringTimer = undefined
  desktopNotice?.close()
  desktopNotice = undefined
}
function startRinging(key) {
  stopRinging()
  if (!key || !notifications.loaded || !notifications.settings.events.incoming_calls) return
  const open = () => { if (incoming.value?.contact) router.push({ name: 'Inbox', params: { contact: incoming.value.contact } }); else router.push({name:'VoiceCalls'}) }
  desktopNotice = ringIncoming(key, open, true)
  // One notification for a waiting call; repeat only when answerable.
  if(waiting.value)return
  ringTimer = setInterval(() => {
    if (ringKey.value !== key || waiting.value) { stopRinging(); return }
    ringIncoming(key, open)
  }, 3000)
}
watch([ringKey, waiting, () => notifications.loaded, () => notifications.settings.events.incoming_calls], ([key]) => startRinging(key))
watch(localBusy,()=>void refresh())
async function refresh() {
  if (!alive || loading) return
  loading = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (alive) {
      handset.acceptSnapshot(result.handset_calls)
      const rows = result.enabled ? waitingCalls(result.rows) : []
      queueRows.value=rows
      count.value = rows.length
      if (incoming.value?.name !== rows[0]?.name) error.value = ''
      const next=rows[0]||null;lastOk=Date.now();if(!sameSnapshot(incoming.value,next))incoming.value=next
    }
  } catch(e) { handset.unavailable();if (alive&&(accessFailure(e)||Date.now()-lastOk>12000)) { count.value = 0; incoming.value = null;queueRows.value=[] } }
  finally { loading = false }
}
async function accept() {
  if (!incoming.value || waiting.value || !incoming.value.can_answer) return
  error.value = ''
  try { await answer(incoming.value) } catch (err) { error.value = errorMessage(err) } finally { await refresh() }
}
async function acceptSecond(){if(!canHoldAnswer(incoming.value))return;error.value='';try{await holdAndAnswer(incoming.value)}catch(e){error.value=errorMessage(e)}finally{await refresh()}}
onMounted(() => {
  socket = useSocket()
  socket.on('onechat_voice_incoming', refresh)
  socket.on('onechat_call_activity', refresh)
  socket.on('connect', refresh)
  window.addEventListener('focus', refresh)
  window.addEventListener('online', refresh)
  refresh()
  timer = setInterval(refresh, 4000)
})
onBeforeUnmount(() => {
  alive = false
  clearInterval(timer)
  stopRinging()
  window.removeEventListener('focus', refresh)
  window.removeEventListener('online', refresh)
  socket?.off('onechat_voice_incoming', refresh)
  socket?.off('onechat_call_activity', refresh)
  socket?.off('connect', refresh)
})
</script>
