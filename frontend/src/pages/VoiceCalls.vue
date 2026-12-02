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
    <div v-if="active" class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4">
      <div class="flex items-center justify-between gap-3">
        <div class="min-w-0">
          <h2 class="truncate text-base font-medium text-ink-gray-9">{{ active.contact }}</h2>
          <p class="text-sm text-ink-gray-6">{{ __(active.status) }} · {{ __('Media') }}: {{ state }}</p>
        </div>
        <Badge :theme="state === 'connected' ? 'green' : 'amber'">{{ __(state) }}</Badge>
      </div>
      <audio ref="audio" autoplay playsinline controls class="w-full" />
      <div class="flex flex-wrap gap-2">
        <Button :icon-left="muted ? 'lucide-mic-off' : 'lucide-mic'" :label="muted ? __('Unmute') : __('Mute')" @click="toggleMute" />
        <Button :icon-left="active.status === 'Held' ? 'lucide-play' : 'lucide-pause'" :label="active.status === 'Held' ? __('Resume') : __('Hold')" :disabled="busy" @click="run(active.status === 'Held' ? 'resume' : 'hold')" />
        <Button variant="subtle" icon-left="lucide-phone-forwarded" :label="__('Transfer')" :disabled="busy" @click="openTransfer" />
        <Button theme="red" variant="solid" icon-left="lucide-phone-off" :label="__('End call')" :loading="busy" @click="run('hangup')" />
      </div>
      <div v-if="transferOpen" class="flex flex-wrap items-end gap-2 border-t border-outline-gray-1 pt-3">
        <FormControl v-model="targetTeam" type="select" :options="teamOptions" :label="__('Transfer to team')" class="min-w-[180px] flex-1" />
        <Button variant="solid" :label="__('Transfer call')" :disabled="!targetTeam || busy || transferring" :loading="transferring" @click="sendTransfer" />
        <Button variant="ghost" :label="__('Cancel')" :disabled="transferring" @click="transferOpen = false" />
      </div>
      <p class="text-xs text-ink-gray-5">{{ __('Keep this page open during the call. If audio does not autoplay, use the audio player.') }}</p>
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
        <Button v-if="['Ringing', 'Queued'].includes(row.status)" theme="green" variant="solid" icon-left="lucide-phone" :label="row.prepared ? __('Answer') : __('Preparing')" :disabled="!row.prepared || busy || !!active" @click="accept(row)" />
        <Button variant="ghost" :label="__('Conversation')" :disabled="!!active || busy" @click="router.push({ name: 'Inbox', params: { contact: row.contact } })" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { onBeforeRouteLeave, useRouter } from 'vue-router'
import { Badge, Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { errorMessage, formatDateTime } from '@/utils/format'
import { translate as __ } from '@/translation'

const router = useRouter()
const rows = ref([])
const enabled = ref(false)
const loading = ref(false)
const error = ref('')
const audio = ref(null)
const transferOpen = ref(false)
const transferring = ref(false)
const teamOptions = ref([])
const targetTeam = ref('')
const { active, busy, state, muted, remote, answer, toggleMute, control, release } = useVoiceCall()
let timer
let alive = true
async function load() {
  if (loading.value || !alive) return
  loading.value = true
  try {
    const result = await call('onechat.calling.agent.calls')
    if (!alive) return
    rows.value = result.rows || []
    enabled.value = result.enabled
    if (active.value && !busy.value && !transferring.value) {
      const row = rows.value.find(item => item.name === active.value.name)
      if (row) {
        const current = await call('onechat.calling.agent.heartbeat', { name: row.name })
        if (alive && active.value?.name === row.name) {
          if (['Connected', 'Held'].includes(current.status)) active.value = current
          else release()
        }
      } else release()
    }
  } catch (err) {
    if (alive) error.value = errorMessage(err)
  } finally { loading.value = false }
}
async function accept(row) {
  error.value = ''
  try { await answer(row); await load() } catch (err) { error.value = errorMessage(err) }
}
async function openTransfer() {
  if (!active.value || busy.value) return
  error.value = ''
  try {
    const teams = await call('onechat.calling.agent.teams', { name: active.value.name })
    teamOptions.value = [{ label: __('Select team'), value: '' }, ...teams.map(team => ({ label: team, value: team }))]
    targetTeam.value = ''
    transferOpen.value = true
  } catch (err) { error.value = errorMessage(err) }
}
async function sendTransfer() {
  if (!active.value || !targetTeam.value || transferring.value) return
  transferring.value = true
  error.value = ''
  try {
    await call('onechat.calling.agent.transfer', { name: active.value.name, team: targetTeam.value })
    transferOpen.value = false
    release()
    await load()
  } catch (err) { error.value = errorMessage(err) }
  finally { transferring.value = false }
}
async function run(op) {
  error.value = ''
  try { await control(op); await load() } catch (err) { error.value = errorMessage(err) }
}
watch([remote, audio], async () => {
  await nextTick()
  if (audio.value && remote.value) {
    audio.value.srcObject = remote.value
    audio.value.play().catch(() => {})
  }
})
onMounted(() => { load(); timer = setInterval(load, 4000) })
onBeforeRouteLeave(async () => {
  if (busy.value || transferring.value) return false
  if (!active.value) return true
  if (!window.confirm(__('End the call before leaving this page?'))) return false
  try { await control('hangup'); return true } catch { return false }
})
onBeforeUnmount(() => { alive = false; clearInterval(timer); release() })
</script>
