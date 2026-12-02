<template>
  <div class="flex h-full flex-col">
    <div class="flex items-center gap-2 border-b border-outline-gray-1 p-3">
      <span class="lucide-phone-call size-4 text-ink-blue-7" />
      <div class="flex-1"><p class="font-medium text-ink-gray-9">{{ __('Test call') }}</p><p class="text-xs text-ink-gray-5">{{ __('Offline rehearsal — no messages or calls') }}</p></div>
      <Button variant="ghost" icon="lucide-x" :label="__('Close')" @click="emit('close')" />
    </div>
    <ScrollArea class="min-h-0 flex-1" viewport-class="p-3">
      <div class="flex flex-col gap-3">
        <FormControl v-model="at" type="text" :label="__('Simulation time (optional)')" placeholder="2026-12-02T10:00:00+04:00" :disabled="busy || !!result" />
        <Button :label="result ? __('Restart') : __('Start test')" :loading="busy" @click="restart" />
        <ErrorMessage :message="error" />
        <template v-if="result">
          <Badge :label="__(result.status)" :theme="result.status === 'waiting' ? 'blue' : result.status === 'limited' ? 'orange' : 'gray'" />
          <div v-for="(row, index) in result.trace" :key="index" class="flex items-center gap-2 rounded-4 border border-outline-gray-2 p-2">
            <span class="lucide-check-circle size-4 text-ink-gray-5" /><span class="text-sm">{{ __(label(row.type)) }}</span>
          </div>
          <p v-if="result.reason" class="text-xs text-ink-gray-5">{{ __(result.reason) }}</p>
          <div v-if="result.options?.length" class="grid grid-cols-2 gap-2">
            <Button v-for="option in result.options" :key="option" :label="__(outcomeLabel(option))" :disabled="busy" @click="choose(option)" />
          </div>
        </template>
      </div>
    </ScrollArea>
  </div>
</template>
<script setup>
import { ref } from 'vue'
import { Badge, Button, ErrorMessage, FormControl, ScrollArea, call } from 'frappe-ui'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ graph: { type: Function, required: true } })
const emit = defineEmits(['close', 'path'])
const result = ref(null), busy = ref(false), error = ref(''), at = ref('')
let snapshot = '', clock = '', outcomes = []
const names = { greeting:'Speak a message', menu:'Ask with keypad menu', gather:'Collect digits', timing:'Check business hours', transfer:'Transfer call to team', hangup:'End call' }
function label(kind) { return names[kind] || kind }
function outcomeLabel(value) { return value.startsWith('digit:') ? __('Key {0}').format(value.slice(6)) : value.replaceAll('_', ' ') }
async function rehearse() {
  if (busy.value) return
  busy.value = true
  error.value = ''
  try {
    result.value = await call('onechat.calling.unified_api.simulate', { graph_json: snapshot, outcomes: JSON.stringify(outcomes), at: clock })
    const visited = result.value.trace.map(row => row.node).filter(Boolean)
    emit('path', { visited, waiting: result.value.status === 'waiting' ? visited.at(-1) : null, failed: result.value.status === 'limited' })
  } catch (err) { error.value = errorMessage(err); result.value = null }
  finally { busy.value = false }
}
function restart() {
  if (busy.value) return
  snapshot = JSON.stringify(props.graph())
  clock = at.value || new Date().toISOString()
  outcomes = []
  rehearse()
}
function choose(option) { if (!busy.value) { outcomes.push(option); rehearse() } }
</script>
