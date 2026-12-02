<template>
  <div class="flex min-h-0 flex-1 flex-col bg-surface-base">
    <AppHeader :title="__('Legacy IVR flows')">
      <template #actions>
        <Button variant="subtle" :label="__('Simulate')" :disabled="!!busy" @click="startSimulation" />
        <Button variant="subtle" :label="__('Check')" :loading="busy === 'check'" :disabled="!!busy" @click="check" />
        <Button variant="subtle" :label="__('Save draft')" :loading="busy === 'save'" :disabled="!!busy || !dirty" @click="save" />
        <Button variant="solid" :label="__('Publish')" :loading="busy === 'publish'" :disabled="!!busy || dirty || !form.name" @click="publish" />
      </template>
    </AppHeader>
    <div class="flex flex-wrap items-end gap-3 border-b border-outline-gray-2 p-3">
      <FormControl :model-value="form.name || ''" type="select" class="min-w-[180px]" :label="__('Open IVR')" :options="flowOptions" :disabled="!!busy || dirty" @update:model-value="openFlow" />
      <FormControl v-model="form.flow_name" class="min-w-[180px] flex-1" :label="__('Flow name')" :disabled="!!busy" />
      <Badge v-if="dirty" theme="amber">{{ __('Unsaved') }}</Badge>
      <Badge v-if="form.published_version" theme="gray">{{ __('Published v{0}').format(form.published_version) }}</Badge>
      <Button variant="subtle" :label="__('New flow')" :disabled="!!busy || dirty" @click="reset" />
      <Button v-if="dirty" variant="ghost" :label="__('Discard changes')" :disabled="!!busy" @click="discard" />
    </div>
    <div class="border-b border-outline-gray-1 px-3 py-2 text-xs text-ink-gray-6">{{ __('Legacy IVR definitions. Import a copy from Flows to use the unified canvas. Existing routing remains unchanged.') }}</div>
    <ErrorMessage :message="error" class="px-3 py-2" />
    <div v-if="simulation" class="flex flex-wrap items-center gap-2 border-b border-outline-gray-2 p-3 text-sm">
      <Badge>{{ __(simulation.status) }}</Badge>
      <span v-if="simulation.reason" class="text-xs text-ink-gray-5">{{ __(simulation.reason) }}</span>
      <span class="text-xs text-ink-gray-5">{{ __('Offline rehearsal of the captured draft; no call is placed.') }}</span>
      <span>{{ simulation.trace.map(row => __(IVR_NODES[row.type]?.label || row.type)).join(' → ') }}</span>
      <Button v-for="outcome in simulation.options || []" :key="outcome" size="sm" :label="__(outputLabel(outcome))" :disabled="!!busy" @click="simulateOutcome(outcome)" />
      <Button variant="ghost" :label="__('Close simulation')" @click="simulation = null" />
    </div>
    <div v-if="form.name && revisionRows.length" class="flex flex-wrap items-end gap-2 border-b border-outline-gray-2 p-3">
      <FormControl v-model="selectedRevision" type="select" :label="__('Published history')" :options="revisionOptions" :disabled="!!busy || dirty" />
      <Button variant="subtle" :label="__('Restore as draft')" :disabled="!!busy || dirty || !selectedRevision" @click="restoreRevision" />
      <span class="text-xs text-ink-gray-5">{{ __('Restoring does not change the active published version.') }}</span>
    </div>
    <div class="flex min-h-0 flex-1 flex-col overflow-auto lg:flex-row">
      <aside class="flex shrink-0 flex-wrap gap-1 border-b border-outline-gray-2 p-2 lg:w-48 lg:flex-col lg:border-b-0 lg:border-r">
        <p class="w-full px-2 py-1 text-xs font-medium text-ink-gray-6">{{ __('Add a step') }}</p>
        <Button v-for="(step, kind) in IVR_NODES" :key="kind" variant="ghost" :icon-left="step.icon" :label="__(step.label)" :disabled="!!busy" @click="addNode(kind)" />
      </aside>
      <div class="relative min-h-[360px] min-w-0 flex-1">
        <VueFlow
          v-model:nodes="nodes"
          v-model:edges="edges"
          class="onechat-flow"
          :nodes-draggable="!busy"
          :nodes-connectable="!busy"
          :delete-key-code="null"
          :min-zoom="0.2"
          :max-zoom="2"
          fit-view-on-init
          @connect="connect"
          @node-click="({ node }) => { selectedNode = node.id; selectedEdge = '' }"
          @edge-click="({ edge }) => { selectedEdge = edge.id; selectedNode = '' }"
          @pane-click="clearSelection"
        >
          <template #node-ivr="nodeProps">
            <IVRNode :data="{ ...nodeProps.data, entry: nodeProps.id === entry }" :selected="nodeProps.selected" />
          </template>
          <Background :gap="16" :size="1.2" />
          <Controls position="bottom-left" />
        </VueFlow>
      </div>
      <aside class="flex shrink-0 flex-col gap-3 border-t border-outline-gray-2 p-3 lg:w-80 lg:border-l lg:border-t-0">
        <template v-if="node">
          <h3 class="text-base font-medium text-ink-gray-9">{{ __(IVR_NODES[node.data.kind].label) }}</h3>
          <Button :label="entry === node.id ? __('Entry node') : __('Make entry node')" :disabled="entry === node.id || !!busy" @click="entry = node.id" />
          <FormControl v-if="'prompt' in config" v-model="config.prompt" type="textarea" :label="__('Spoken prompt')" :disabled="!!busy" />
          <FormControl v-if="'team' in config" v-model="config.team" type="select" :options="teamOptions" :label="__('Team')" :disabled="!!busy" />
          <FormControl v-if="'flow' in config" v-model="config.flow" type="select" :options="targetOptions" :label="__('Destination flow')" :disabled="!!busy" />
          <FormControl v-for="key in numericKeys" :key="key" v-model="config[key]" type="number" :label="__(key)" :disabled="!!busy" />
          <template v-if="node.data.kind === 'timing'">
            <FormControl v-model="config.timezone" :label="__('Time zone (IANA)')" :disabled="!!busy" />
            <FormControl v-model="config.start" type="time" :label="__('Start')" :disabled="!!busy" />
            <FormControl v-model="config.end" type="time" :label="__('End')" :disabled="!!busy" />
            <div class="flex flex-wrap gap-1">
              <Button v-for="(day, index) in days" :key="day" :variant="config.days.includes(index) ? 'solid' : 'subtle'" size="sm" :label="__(day)" :disabled="!!busy" @click="toggleDay(index)" />
            </div>
          </template>
          <p v-if="node.data.kind === 'http_callback'" class="text-sm text-ink-gray-5">{{ __('This step cannot be published until approved callback handlers are available.') }}</p>
          <Button theme="red" variant="subtle" :label="__('Remove step')" :disabled="!!busy" @click="removeNode" />
        </template>
        <template v-else-if="edge">
          <h3 class="text-base font-medium">{{ __('Connection') }}</h3>
          <FormControl :model-value="edge.label" type="select" :label="__('Outcome')" :options="edgeOptions" :disabled="!!busy" @update:model-value="value => edge.label = value" />
          <Button theme="red" variant="subtle" :label="__('Remove connection')" :disabled="!!busy" @click="edges = edges.filter(item => item.id !== selectedEdge); clearSelection()" />
        </template>
        <p v-else class="text-sm text-ink-gray-5">{{ __('Add steps, drag the bottom connector to another step, then select the connection to choose its outcome.') }}</p>
      </aside>
    </div>
  </div>
</template>

<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Badge, Button, ErrorMessage, FormControl, call, toast } from 'frappe-ui'
import { VueFlow, MarkerType } from '@vue-flow/core'
import { Background } from '@vue-flow/background'
import { Controls } from '@vue-flow/controls'
import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'
import '@vue-flow/controls/dist/style.css'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import IVRNode from '@/components/FlowBuilder/IVRNode.vue'
import { IVR_NODES, outputLabel } from '@/components/FlowBuilder/ivrCatalog'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'

const API = 'onechat.calling.flows'
const nodes = ref([])
const edges = ref([])
const entry = ref('')
const form = reactive({ name: '', flow_name: '', modified: '', published_version: 0 })
const flowRows = ref([])
const choices = ref({ teams: [], flows: [] })
const selectedNode = ref('')
const selectedEdge = ref('')
const busy = ref('')
const error = ref('')
const saved = ref('')
const revisionRows = ref([])
const selectedRevision = ref('')
const revisionOptions = computed(() => [{label: __('Select revision'), value: ''}, ...revisionRows.value.map(row => ({label: __('Version {0}').format(row.revision) + ' · ' + row.published_at, value: String(row.revision)}))])
const simulation = ref(null)
let simulationGraph = ''
let simulationName
let simulationTime
let simulationInputs = []
const days = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const node = computed(() => nodes.value.find(item => item.id === selectedNode.value))
const edge = computed(() => edges.value.find(item => item.id === selectedEdge.value))
const config = computed(() => node.value?.data.config || {})
const numericKeys = computed(() => ['timeout', 'retries', 'digits'].filter(key => key in config.value))
const flowOptions = computed(() => [{ label: __('Select an IVR flow'), value: '' }, ...flowRows.value.map(row => ({ label: row.flow_name, value: row.name }))])
const teamOptions = computed(() => [{ label: __('Select team'), value: '' }, ...choices.value.teams.map(team => ({ label: team, value: team }))])
const targetOptions = computed(() => [{ label: __('Select flow'), value: '' }, ...choices.value.flows.filter(row => row.name !== form.name).map(row => ({ label: row.flow_name, value: row.name }))])
const edgeOptions = computed(() => {
  if (!edge.value) return []
  const source = nodes.value.find(item => item.id === edge.value.source)
  return (IVR_NODES[source?.data.kind]?.outputs || []).filter(outcome => !edges.value.some(item => item.id !== edge.value.id && item.source === edge.value.source && item.label === outcome)).map(outcome => ({ label: __(outputLabel(outcome)), value: outcome }))
})

function graph() {
  return {
    version: 2,
    entry_node: entry.value,
    nodes: nodes.value.map(({ id, position, data }) => {
      const cfg = { ...data.config }
      for (const key of ['timeout', 'retries', 'digits']) if (key in cfg) cfg[key] = cfg[key] === '' || cfg[key] == null ? null : Number(cfg[key])
      return { id, type: data.kind, position: { x: position.x, y: position.y }, config: cfg }
    }),
    edges: edges.value.map(({ source, target, label }) => ({ from: source, to: target, condition: label })),
  }
}
const fingerprint = computed(() => JSON.stringify([form.flow_name, graph()]))
const dirty = computed(() => saved.value !== fingerprint.value)

function clearSelection() { selectedNode.value = ''; selectedEdge.value = '' }
function addNode(kind) {
  if (!IVR_NODES[kind]) return
  const id = crypto.randomUUID()
  nodes.value.push({ id, type: 'ivr', position: { x: 100 + (nodes.value.length % 3) * 220, y: 80 + Math.floor(nodes.value.length / 3) * 130 }, data: { kind, config: JSON.parse(JSON.stringify(IVR_NODES[kind].config)) } })
  if (!entry.value) entry.value = id
  selectedNode.value = id
  selectedEdge.value = ''
}
function removeNode() {
  const id = selectedNode.value
  nodes.value = nodes.value.filter(item => item.id !== id)
  edges.value = edges.value.filter(item => item.source !== id && item.target !== id)
  if (entry.value === id) entry.value = nodes.value[0]?.id || ''
  clearSelection()
}
function connect({ source, target }) {
  const kind = nodes.value.find(item => item.id === source)?.data.kind
  const outcome = IVR_NODES[kind]?.outputs.find(value => !edges.value.some(item => item.source === source && item.label === value))
  if (!outcome) { error.value = __('All available outcomes for this step are connected.'); return }
  const id = crypto.randomUUID()
  edges.value.push({ id, source, target, label: outcome, markerEnd: MarkerType.ArrowClosed })
  selectedEdge.value = id
  selectedNode.value = ''
}
function toggleDay(index) {
  const old = config.value.days
  config.value.days = old.includes(index) ? old.filter(value => value !== index) : [...old, index].sort()
}
function apply(doc) {
  simulation.value = null; revisionRows.value = []; selectedRevision.value = ''
  Object.assign(form, { name: doc.name || '', flow_name: doc.flow_name || '', modified: doc.modified || '', published_version: doc.published_version || 0 })
  const data = doc.draft_json ? JSON.parse(doc.draft_json) : { nodes: [], edges: [], entry_node: '' }
  nodes.value = data.nodes.map((item, index) => ({ id: item.id, type: 'ivr', position: item.position || { x: 100, y: index * 130 }, data: { kind: item.type, config: { ...IVR_NODES[item.type]?.config, ...item.config } } }))
  edges.value = data.edges.map(item => ({ id: crypto.randomUUID(), source: item.from, target: item.to, label: item.condition || 'default', markerEnd: MarkerType.ArrowClosed }))
  entry.value = data.entry_node || ''
  clearSelection()
  saved.value = fingerprint.value
}
function reset() { apply({}); error.value = '' }
async function refreshLists() { [flowRows.value, choices.value] = await Promise.all([call(API + '.list_flows'), call(API + '.choices')]) }
async function attempt(key, fn) {
  if (busy.value) return
  busy.value = key; error.value = ''
  try { await fn() } catch (err) { error.value = errorMessage(err) } finally { busy.value = '' }
}
async function refreshRevisions() { revisionRows.value = form.name ? await call(API + '.revisions', { name: form.name }) : [] }
async function openFlow(name) { return attempt('load', async () => { if (name) { apply(await call(API + '.get_flow', { name })); await refreshRevisions() } else reset() }) }
async function restoreRevision() {
  return attempt('restore', async () => {
    apply(await call(API + '.restore_draft', { name: form.name, revision: Number(selectedRevision.value), modified: form.modified }))
    await refreshRevisions()
    toast.success(__('Revision restored as draft'))
  })
}
async function runSimulation() {
  simulation.value = await call(API + '.simulate', { draft_json: simulationGraph, name: simulationName, at: simulationTime, outcomes: JSON.stringify(simulationInputs) })
}
async function startSimulation() {
  return attempt('simulate', async () => { simulationGraph = JSON.stringify(graph()); simulationName = form.name || undefined; simulationTime = new Date().toISOString(); simulationInputs = []; await runSimulation() })
}
async function simulateOutcome(outcome) {
  return attempt('simulate', async () => { simulationInputs.push(outcome); try { await runSimulation() } catch (err) { simulationInputs.pop(); throw err } })
}
async function discard() { return openFlow(form.name) }
async function check() { return attempt('check', async () => { await call(API + '.check_graph', { draft_json: JSON.stringify(graph()), name: form.name || undefined }); toast.success(__('IVR definition is valid')) }) }
async function save() {
  return attempt('save', async () => {
    apply(await call(API + '.save_draft', { flow_name: form.flow_name, draft_json: JSON.stringify(graph()), name: form.name || undefined, modified: form.modified || undefined }))
    await refreshLists()
    await refreshRevisions()
    toast.success(__('Draft saved'))
  })
}
async function publish() {
  return attempt('publish', async () => {
    apply(await call(API + '.publish_flow', { name: form.name, modified: form.modified }))
    await refreshLists()
    await refreshRevisions()
    toast.success(__('Definition published. Voice runtime remains inactive.'))
  })
}
reset()
onMounted(() => attempt('load', refreshLists))
</script>
