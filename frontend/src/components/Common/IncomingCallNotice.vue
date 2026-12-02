<template>
  <div v-if="count && !active && !busy && route.name !== 'VoiceCalls'" class="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] right-4 z-30 flex max-w-[calc(100vw-2rem)] items-center gap-3 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:bottom-6" role="status">
    <span class="lucide-phone-incoming size-5 text-ink-green-3" aria-hidden="true" />
    <div class="min-w-0 flex-1">
      <p class="text-sm font-medium text-ink-gray-9">{{ __('Incoming WhatsApp calls') }}</p>
      <p class="text-xs text-ink-gray-5">{{ count }} {{ __('waiting') }}</p>
    </div>
    <Button variant="solid" size="sm" :label="__('Open calls')" @click="router.push({ name: 'VoiceCalls' })" />
  </div>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Button, call } from 'frappe-ui'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useSocket } from '@/data/socket'
import { translate as __ } from '@/translation'
const route = useRoute()
const router = useRouter()
const count = ref(0)
const { active, busy } = useVoiceCall()
let alive = true
let loading = false
let timer
let socket
async function refresh() {
  if (!alive || loading) return
  loading = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (alive) count.value = result.enabled ? (result.rows || []).filter(row => row.can_answer && ['Ringing', 'Queued'].includes(row.status)).length : 0
  } catch { if (alive) count.value = 0 }
  finally { loading = false }
}
onMounted(() => {
  socket = useSocket()
  socket.on('onechat_voice_incoming', refresh)
  socket.on('connect', refresh)
  refresh()
  timer = setInterval(refresh, 12000)
})
onBeforeUnmount(() => {
  alive = false
  clearInterval(timer)
  socket?.off('onechat_voice_incoming', refresh)
  socket?.off('connect', refresh)
})
</script>
