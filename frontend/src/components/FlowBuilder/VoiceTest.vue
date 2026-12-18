<template>
  <div class="flex h-full flex-col">
    <div class="flex items-center gap-2 border-b border-outline-gray-2 p-3">
      <span class="lucide-phone-call size-5 text-ink-blue-6" />
      <h3 class="flex-1 text-base font-medium">{{ __('Test call') }}</h3>
      <Button variant="ghost" icon="lucide-x" :label="__('Close')" @click="emit('close')" />
    </div>
    <div class="flex min-h-0 flex-1 flex-col gap-3 overflow-auto p-3">
      <p class="rounded-4 bg-surface-gray-2 p-3 text-sm text-ink-gray-6">{{ __('Offline voice rehearsal. No call, message or record mutation is performed. Reset after editing the canvas.') }}</p>
      <Button variant="solid" icon-left="lucide-play" :label="__('Start / reset')" :loading="busy" @click="start" />
      <ErrorMessage :message="error" />
      <Badge v-if="result">{{ __(result.status) }}</Badge>
      <div v-for="(row,index) in result?.trace || []" :key="index" class="rounded-4 border border-outline-gray-2 p-2 text-sm">
        <span class="text-ink-gray-5">{{ index + 1 }}. </span>{{ __(row.type === 'dial_extension' ? 'Dial agent extension' : row.type === 'transfer_user' ? 'Transfer call to agent' : row.type === 'continue_chat' ? 'Continue in chat' : (voiceLabel(row.type) || IVR_NODES[row.type]?.label || row.type)) }}
      </div>
      <p v-if="result?.options?.length" class="text-sm font-medium">{{ __('Choose an outcome') }}</p>
      <div class="flex flex-wrap gap-2">
        <Button v-for="outcome in result?.options || []" :key="outcome" :label="__(handoffLabel(outcome))" :disabled="busy" @click="choose(outcome)" />
      </div>
    </div>
  </div>
</template>
<script setup>
import { ref } from 'vue'
import { Badge, Button, ErrorMessage, call } from 'frappe-ui'
import { IVR_NODES, outputLabel } from './ivrCatalog'
import { VOICE_CATALOG } from './voiceCatalog'
function voiceLabel(kind) { return VOICE_CATALOG.find(n => n.type === 'voice_' + kind)?.label }
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ graph: { type: Function, required: true } })
const emit = defineEmits(['close','path'])
const result = ref(null), error = ref(''), busy = ref(false)
let snapshot, at, outcomes
async function simulate() {
  busy.value = true; error.value = ''
  try {
    result.value = await call('onechat.calling.unified_api.simulate', { graph_json: snapshot, at, outcomes: JSON.stringify(outcomes) })
    const visited = (result.value.trace || []).map(row => row.node).filter(Boolean)
    emit('path', { visited, waiting: result.value.status === 'waiting' ? visited.at(-1) : null, failed: result.value.status === 'limited' })
  } catch (err) { result.value = null; error.value = errorMessage(err); emit('path', { visited: [], waiting: null, failed: false }) }
  finally { busy.value = false }
}
function start() { snapshot = JSON.stringify(props.graph()); at = new Date().toISOString(); outcomes = []; return simulate() }
function handoffLabel(outcome) { return ({ confirm_chat:'Confirm message', decline_chat:'Decline message', no_input:'No input', default:'Success / next', error:'Unavailable / error', existing:'Existing conversation', new:'New conversation' })[outcome] || outputLabel(outcome) }
function choose(outcome) { if (!busy.value) { outcomes.push(outcome); return simulate() } }
</script>
