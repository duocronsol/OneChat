<template>
  <AppHeader :title="__('WhatsApp calls')">
    <template #actions>
      <Button variant="subtle" icon-left="lucide-refresh-cw" :label="__('Refresh')" :loading="loading" @click="load" />
    </template>
  </AppHeader>
  <div class="mx-auto flex w-full max-w-5xl flex-col gap-4 overflow-auto p-4 sm:p-6">
    <ErrorMessage :message="error" />
    <div v-if="!enabled" class="rounded-6 border border-outline-gray-2 p-4">
      <h2 class="text-base font-medium text-ink-gray-9">{{ __('Calling is not enabled') }}</h2>
      <p class="mt-1 text-sm text-ink-gray-6">{{ __('WhatsApp Calling needs a verified voice service and an explicitly enabled account. Messaging is unaffected.') }}</p>
    </div>
    <div v-if="enabled" class="flex flex-col gap-2">
      <h2 class="text-base font-medium text-ink-gray-9">{{ __('Incoming calls') }}</h2>
      <p class="text-sm text-ink-gray-5">{{ __('Staging calls and IVR team queues. Only authorized conversations are shown.') }}</p>
      <div v-if="!rows.length && !loading" class="rounded-6 border border-outline-gray-2 p-5 text-sm text-ink-gray-5">{{ __('No active calls') }}</div>
      <div v-for="row in rows" :key="row.name" class="flex flex-wrap items-center gap-3 rounded-6 border border-outline-gray-2 p-3">
        <span class="flex size-9 shrink-0 items-center justify-center rounded-4 bg-surface-gray-2 text-ink-gray-7"><span class="lucide-phone-incoming size-5" aria-hidden="true" /></span>
        <div class="min-w-0 flex-1">
          <p class="truncate text-sm font-medium text-ink-gray-9">{{ row.contact }}</p>
          <p class="text-xs text-ink-gray-5">{{ row.account }}{{ row.queue_team ? ' · ' + row.queue_team : '' }} · {{ formatDateTime(row.started_at) }}</p>
        </div>
        <Badge>{{ __(row.status) }}</Badge>
        <Button v-if="['Ringing', 'Queued'].includes(row.status)" theme="green" variant="solid" icon-left="lucide-phone" :label="!row.prepared ? __('Preparing') : row.can_answer ? __('Answer') : __('Waiting for offer')" :disabled="!row.can_answer || busy || !!active" @click="accept(row)" />
        <Button variant="ghost" :label="__('Conversation')" :disabled="busy" @click="router.push({ name: 'Inbox', params: { contact: row.contact } })" />
      </div>
    </div>
    <VoiceHistoryPanel />
  </div>
</template>

<script setup>
import { onBeforeUnmount, onMounted, ref } from 'vue'
import { useRouter } from 'vue-router'
import { Badge, Button, ErrorMessage, call } from 'frappe-ui'
import VoiceHistoryPanel from '@/components/Inbox/VoiceHistoryPanel.vue'
import { embedded } from '@/data/embed'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { errorMessage, formatDateTime } from '@/utils/format'
import { translate as __ } from '@/translation'

const router = useRouter()
const rows = ref([])
const enabled = ref(false)
const loading = ref(false)
const error = ref('')
const { active, busy, answer } = useVoiceCall()
let timer
let alive = true
async function load() {
  if (loading.value || !alive) return
  loading.value = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (!alive) return
    rows.value = result.rows || []
    enabled.value = result.enabled && !embedded
  } catch (err) {
    if (alive) error.value = errorMessage(err)
  } finally { loading.value = false }
}
async function accept(row) {
  error.value = ''
  try { await answer(row); await load() } catch (err) { error.value = errorMessage(err) }
}
onMounted(() => { load(); timer = setInterval(load, 4000) })
onBeforeUnmount(() => { alive = false; clearInterval(timer) })
</script>
