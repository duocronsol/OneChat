<template>
  <section class="flex flex-col gap-3">
    <div class="flex flex-wrap items-end gap-2">
      <h2 class="mr-auto text-base font-medium">{{ __('Call history') }}</h2>
      <FormControl v-model="direction" type="select" :options="directions" :label="__('Direction')" />
      <FormControl v-model="days" type="select" :options="periods" :label="__('Period')" />
      <FormControl v-model="status" type="select" :options="statuses" :label="__('Status')" />
      <Button variant="subtle" icon-left="lucide-refresh-cw" :label="__('Refresh')" :loading="loading" @click="load(true)" />
    </div>
    <ErrorMessage :message="error" />
    <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
      <div v-for="item in metrics" :key="item.label" class="rounded-4 border border-outline-gray-2 p-3">
        <p class="text-xs text-ink-gray-5">{{ __(item.label) }}</p>
        <p class="mt-1 text-xl font-semibold tabular-nums">{{ item.value }}</p>
      </div>
    </div>
    <p class="text-xs text-ink-gray-5">{{ __('Metrics summarize visible records on this page only. Wait time starts at call arrival; post-handoff time includes hold and transfers. Handoff and transfer counts are recorded for calls processed after this update.') }}</p>
    <div v-if="!rows.length && !loading" class="rounded-4 border border-outline-gray-2 p-4 text-sm text-ink-gray-5">{{ __('No visible calls in this page') }}</div>
    <div v-for="row in rows" :key="row.name" class="flex flex-wrap items-center gap-3 rounded-4 border border-outline-gray-2 p-3">
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{ row.contact }}</p>
        <p class="text-xs text-ink-gray-5">{{ row.direction==='Outbound'?__('Outgoing'):__('Incoming') }} · {{ formatDateTime(row.started_at) }} · {{ row.queue_team || row.account }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Agent') }}: {{ row.agent || '—' }}</p>
        <p v-if="row.handoff_count || row.transfer_count" class="text-xs text-ink-gray-5">{{ __('Handoffs') }}: {{ row.handoff_count || 0 }} · {{ __('Transfers') }}: {{ row.transfer_count || 0 }}</p>
      </div>
      <Badge>{{ __(row.status) }}</Badge>
      <div class="min-w-[72px] text-right text-xs tabular-nums">
        <p>{{ __('Duration') }} {{ duration(row.duration_seconds) }}</p>
        <p class="text-ink-gray-5">{{ __('Wait') }} {{ duration(row.wait_seconds) }}</p>
      </div>
      <Button v-if="row.direction!=='Outbound'" variant="ghost" size="sm" :label="__('Call journey')" :disabled="journeyLoading" @click="showJourney(row)" />
      <Button variant="ghost" size="sm" :label="__('Conversation')" @click="router.push({ name: 'Inbox', params: { contact: row.contact } })" />
    </div>
    <div v-if="journey" class="rounded-4 border border-outline-gray-2 p-3 text-sm">
      <div class="flex items-center justify-between">
        <p class="font-medium">{{ __('Call journey') }} · {{ journey.contact }} <span v-if="journey.revision" class="text-xs text-ink-gray-5">· {{ __('Version {0}').format(journey.revision) }}</span></p>
        <Button variant="ghost" size="sm" :label="__('Close')" @click="journey = null" />
      </div>
      <p v-if="journey.invited_from" class="mt-2 flex flex-wrap items-center gap-1.5 text-xs text-ink-gray-6">
        <Badge theme="blue">{{ __('Chat invitation') }}</Badge>
        <Badge v-if="journey.invitation_routed" theme="green">{{ __('Routed from call invitation') }}</Badge>
        {{ journey.invited_from.flow }} <span v-if="journey.invited_from.revision">{{ __('Version {0}').format(journey.invited_from.revision) }}</span>
      </p>
      <p v-if="journey.invitation_outcome" class="mt-2 text-xs text-ink-gray-6">{{ __('Invitation routing') }}: {{ __(journey.invitation_outcome) }}</p>
      <p v-if="journey.chat_handoff" class="mt-2 text-xs text-ink-gray-6">{{ __('Chat follow-up') }}: {{ __(journey.chat_handoff) }}</p>
      <p v-if="journey.steps.length" class="mt-2 break-words">{{ journey.steps.map(step => __(step.replaceAll('_', ' '))).join(' → ') }}</p>
      <p v-else class="mt-2 text-ink-gray-5">{{ __('No IVR steps recorded for this call.') }}</p>
    </div>
    <div class="flex items-center justify-between">
      <Button variant="subtle" :label="__('Previous')" :disabled="!start || loading" @click="move(-50)" />
      <span class="text-xs text-ink-gray-5">{{ __('Page') }} {{ Math.floor(start / 50) + 1 }}</span>
      <Button variant="subtle" :label="__('Next')" :disabled="!more || loading" @click="move(50)" />
    </div>
  </section>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Badge, Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import { formatDateTime, errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const router = useRouter()
const direction=ref('Inbound'),directions=[{label:__('Incoming'),value:'Inbound'},{label:__('Outgoing'),value:'Outbound'}]
const days = ref('7'), status = ref(''), start = ref(0), more = ref(false)
const rows = ref([]), summary = ref({}), loading = ref(false), error = ref('')
const periods = [7, 30, 90].map(value => ({ label: String(value) + ' ' + __('days'), value: String(value) }))
const statuses = computed(()=>[{ label: __('All finished calls'), value: '' }, ...['Completed',direction.value==='Outbound'?'Expired':'Missed','Rejected','Failed'].map(value=>({label:__(value),value}))])
let generation = 0
const journey = ref(null), journeyLoading = ref(false)
async function showJourney(row) {
  const id = generation
  journeyLoading.value = true
  error.value = ''
  try {
    const result = await call('onechat.calling.history.journey', { name: row.name })
    if (id === generation) journey.value = { ...result, contact: row.contact }
  } catch (err) { if (id === generation) error.value = errorMessage(err) }
  finally { journeyLoading.value = false }
}
function duration(value) { return value == null ? '—' : Math.floor(value / 60) + ':' + String(value % 60).padStart(2, '0') }
const metrics = computed(() => [{ label:'Visible calls', value:summary.value.total || 0 },{ label:'Agent connected',value:summary.value.agent_connected || 0 },{ label:'Missed',value:summary.value.missed || 0 },{ label:'Average wait',value:duration(summary.value.average_wait_seconds) },{ label:'Transferred calls',value:summary.value.transferred_calls || 0 },{ label:'Agent handoffs',value:summary.value.handoffs || 0 }])
async function load(reset) {
  const id = ++generation
  if (reset) start.value = 0
  loading.value = true; error.value = ''; journey.value = null; rows.value = []; summary.value = {}; more.value = false
  try {
    const result = await call(direction.value==='Outbound'?'onechat.calling.outbound_history.history':'onechat.calling.history.history', { days: Number(days.value), status: status.value || undefined, start: start.value })
    if (id !== generation) return
    rows.value = result.rows; summary.value = result.summary; more.value = result.has_more
  } catch (err) { if (id === generation) error.value = errorMessage(err) }
  finally { if (id === generation) loading.value = false }
}
function move(delta) { start.value = Math.max(0, start.value + delta); load(false) }
watch(direction,()=>{status.value='';load(true)})
watch([days, status], () => load(true), { immediate: true })
</script>
