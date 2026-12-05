<template>
  <div v-if="incoming && !active && !busy && route.name !== 'VoiceCalls'" class="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] right-4 z-30 flex max-w-[calc(100vw-2rem)] items-center gap-3 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:bottom-6" role="status">
    <span class="lucide-phone-incoming size-5 text-ink-green-3" aria-hidden="true" />
    <div class="min-w-0 flex-1">
      <p class="text-sm font-medium text-ink-gray-9">{{ incoming.queue_user ? __('Incoming direct WhatsApp call') : __('Incoming WhatsApp call') }}</p>
      <p class="truncate text-sm text-ink-gray-7">{{ incoming.contact }}</p>
      <p class="text-xs text-ink-gray-5">{{ incoming.account }}<span v-if="count > 1"> · {{ count }} {{ __('waiting') }}</span></p>
      <ErrorMessage :message="error" />
    </div>
    <Button theme="green" variant="solid" size="sm" icon-left="lucide-phone" :label="__('Answer')" @click="accept" />
    <Button variant="subtle" size="sm" :label="__('Open calls')" @click="router.push({ name: 'VoiceCalls' })" />
  </div>
</template>
<script setup>
import { computed, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button, ErrorMessage, call } from 'frappe-ui'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useSocket } from '@/data/socket'
import { notifications, ringIncoming } from '@/data/notifications'
import { errorMessage } from '@/utils/format'
import {sameSnapshot,accessFailure} from '@/utils/stableRefresh'
import { translate as __ } from '@/translation'
const route = useRoute()
const router = useRouter()
const count = ref(0), incoming = ref(null), error = ref('')
const { active, busy, answer } = useVoiceCall()
let alive = true
let loading = false,lastOk=0
let timer
let socket
let ringTimer
let desktopNotice
const ringKey = computed(() => !active.value && !busy.value && incoming.value?.can_answer ? incoming.value.name : null)
function stopRinging() {
  clearInterval(ringTimer)
  ringTimer = undefined
  desktopNotice?.close()
  desktopNotice = undefined
}
function startRinging(key) {
  stopRinging()
  if (!key || !notifications.loaded || !notifications.settings.events.incoming_calls) return
  const open = () => { if (incoming.value?.contact) router.push({ name: 'Inbox', params: { contact: incoming.value.contact } }) }
  desktopNotice = ringIncoming(key, open, true)
  ringTimer = setInterval(() => {
    if (ringKey.value !== key) { stopRinging(); return }
    ringIncoming(key, open)
  }, 3000)
}
watch([ringKey, () => notifications.loaded, () => notifications.settings.events.incoming_calls], ([key]) => startRinging(key))
async function refresh() {
  if (!alive || loading) return
  loading = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (alive) {
      const rows = result.enabled ? (result.rows || []).filter(row => row.can_answer && ['Ringing', 'Queued'].includes(row.status)) : []
      rows.sort((a,b) => (b.wait_seconds || 0) - (a.wait_seconds || 0))
      count.value = rows.length
      if (incoming.value?.name !== rows[0]?.name) error.value = ''
      const next=rows[0]||null;lastOk=Date.now();if(!sameSnapshot(incoming.value,next))incoming.value=next
    }
  } catch(e) { if (alive&&(accessFailure(e)||Date.now()-lastOk>12000)) { count.value = 0; incoming.value = null } }
  finally { loading = false }
}
async function accept() {
  if (!incoming.value || busy.value || active.value) return
  error.value = ''
  try { await answer(incoming.value) } catch (err) { error.value = errorMessage(err) } finally { await refresh() }
}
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
