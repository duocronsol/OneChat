<template>
  <MessageField
    v-if="field.type === 'message'"
    :model-value="modelValue || ''"
    :label="__(field.label)"
    :description="description"
    :placeholder="field.placeholder"
    :required="field.required"
    :compact="!!field.compact"
    :extra-variables="rowVariables"
    :preview="preview"
    @update:model-value="update"
  />

  <div v-else-if="field.type === 'list_source'" class="flex flex-col gap-1.5">
    <Select
      :model-value="customList ? OTHER : modelValue"
      :label="__(field.label)"
      :description="customList ? '' : description"
      :required="field.required"
      :options="listSources"
      :placeholder="__('Pick a list')"
      @update:model-value="pickList"
    />
    <MessageField
      v-if="customList"
      :model-value="modelValue || ''"
      :description="__('A variable that holds a list, for example the reply of an API request.')"
      placeholder="{{http.response.items}}"
      compact
      @update:model-value="update"
    />
  </div>

  <FormControl
    v-else-if="field.type === 'list_field' && customList"
    :model-value="modelValue || ''"
    type="text"
    :label="__(field.label)"
    :description="__('The name of a number field in each item, for example amount.')"
    placeholder="amount"
    @update:model-value="update"
  />

  <Select
    v-else-if="field.type === 'list_field'"
    :model-value="modelValue || NOTHING"
    :label="__(field.label)"
    :description="description"
    :options="listFields"
    @update:model-value="(value) => update(value === NOTHING ? '' : value)"
  />

  <ChoiceEditor
    v-else-if="field.type === 'options'"
    :model-value="modelValue || []"
    :label="__(field.label)"
    :required="field.required"
    :max="field.max || 3"
    :title-limit="field.titleLimit || 20"
    :with-description="!!field.withDescription"
    @update:model-value="update"
  />

  <RulesEditor
    v-else-if="field.type === 'rules'"
    :model-value="modelValue || {}"
    :label="__(field.label)"
    :required="field.required"
    :optional="!field.required"
    @update:model-value="update"
  />

  <TemplateParams
    v-else-if="field.type === 'template_params'"
    :model-value="modelValue || []"
    :template="config[field.templateKey] || ''"
    :label="__(field.label)"
    :scope="field.scope || ''"
    @update:model-value="update"
  />

  <FileField v-else-if="field.type === 'file'" :model-value="modelValue || ''" :label="__(field.label)" @update:model-value="update" />

  <AgentSelect
    v-else-if="field.type === 'agent'"
    :model-value="modelValue || ''"
    :label="__(field.label)"
    :required="field.required"
    @update:model-value="update"
  />

  <div v-else-if="field.type === 'chat_flow'" class="flex flex-col gap-1">
    <FormLabel :label="__(field.label)" :required="field.required" />
    <Combobox :model-value="modelValue || ''" :options="linkedOptions" :loading="linked.loading" :placeholder="__('Select published conversation flow')" @update:model-value="update" />
    <p v-if="linked.error" class="text-xs text-ink-red-4">{{ __('Could not load published flows. Reopen the step to retry.') }}</p>
    <p v-else class="text-xs text-ink-gray-5">{{ __('Only compatible published messaging entries are listed.') }}</p>
  </div>

  <LinkField
    v-else-if="LINKS[field.type]"
    :model-value="modelValue"
    :doctype="LINKS[field.type]"
    :filters="LINK_FILTERS[field.type]"
    :label="__(field.label)"
    :description="description"
    :required="field.required"
    @update:model-value="update"
  />

  <FormControl
    v-else-if="field.type === 'variable'"
    type="text"
    :model-value="modelValue ?? ''"
    :label="__(field.label)"
    :description="description || __('Use it later as {0}').format(variableToken(modelValue || field.placeholder || 'name'))"
    :placeholder="field.placeholder"
    :required="field.required"
    @update:model-value="(value) => update(slug(value))"
  />

  <div v-else-if="field.type === 'voice_days'" class="flex flex-col gap-2">
    <p class="text-sm text-ink-gray-6">{{ __(field.label) }}</p>
    <div class="flex flex-wrap gap-1">
      <Button v-for="(day, index) in voiceDays" :key="day" size="sm"
        :variant="(modelValue || []).includes(index) ? 'solid' : 'subtle'" :label="__(day)"
        @click="update((modelValue || []).includes(index) ? modelValue.filter(value => value !== index) : [...(modelValue || []), index].sort())" />
    </div>
  </div>

  <FormControl
    v-else-if="field.type === 'time'"
    type="time"
    :model-value="modelValue ?? ''"
    :label="__(field.label)"
    :description="description"
    @update:model-value="update"
  />

  <LinkField
    v-else-if="field.type === 'doctype'"
    :model-value="modelValue"
    doctype="DocType"
    :filters="{ istable: 0 }"
    :label="__(field.label)"
    :description="description"
    :required="field.required"
    @update:model-value="update"
  />

  <LinkField
    v-else-if="field.type === 'template'"
    :model-value="modelValue"
    doctype="WhatsApp Templates"
    :label="__(field.label)"
    :description="description"
    :required="field.required"
    @update:model-value="update"
  />

  <FieldPicker
    v-else-if="field.type === 'field'"
    :model-value="modelValue || ''"
    :doctype="config[field.doctypeKey] || ''"
    :label="__(field.label)"
    :description="description"
    :required="field.required"
    @update:model-value="update"
  />

  <ExpressionField
    v-else-if="field.type === 'expression'"
    :model-value="modelValue ?? ''"
    :label="__(field.label)"
    :placeholder="field.placeholder"
    :required="field.required"
    :python="field.python"
    @update:model-value="update"
  />

  <KeyValueEditor
    v-else-if="field.type === 'keyvalue'"
    :model-value="modelValue || {}"
    :label="__(field.label)"
    :doctype="valuesDoctype"
    :key-label="__(field.keyLabel || 'Field')"
    :value-label="__(field.valueLabel || 'Value')"
    :key-placeholder="field.keyPlaceholder"
    :value-placeholder="field.valuePlaceholder"
    :show-required="!field.prefilled"
    :description="description"
    @update:model-value="update"
  />

  <PostPicker
    v-else-if="field.type === 'instagram_posts'"
    :model-value="modelValue || []"
    :label="__(field.label)"
    :description="description"
    @update:model-value="update"
  />

  <ListEditor
    v-else-if="field.type === 'list'"
    :model-value="modelValue || []"
    :label="__(field.label)"
    :placeholder="field.placeholder"
    @update:model-value="update"
  />

  <Switch
    v-else-if="field.type === 'switch'"
    :model-value="!!(modelValue ?? field.default)"
    :label="__(field.label)"
    :description="description"
    @update:model-value="update"
  />

  <Select
    v-else-if="field.type === 'select'"
    :model-value="modelValue"
    :label="__(field.label)"
    :description="description"
    :required="field.required"
    :options="options"
    :placeholder="__('Pick one')"
    @update:model-value="update"
  />

  <FormControl
    v-else
    :type="field.type === 'textarea' ? 'textarea' : field.type === 'number' ? 'number' : 'text'"
    :rows="4"
    :model-value="modelValue ?? ''"
    :label="__(field.label)"
    :description="description"
    :placeholder="field.placeholder"
    :required="field.required"
    @update:model-value="update"
  />
</template>

<script setup>
import { computed, inject, ref, watch } from 'vue'
import { Button, Combobox, FormControl, FormLabel, Select, Switch, createResource } from 'frappe-ui'
import AgentSelect from './AgentSelect.vue'
import ChoiceEditor from './ChoiceEditor.vue'
import ExpressionField from './ExpressionField.vue'
import FileField from './FileField.vue'
import KeyValueEditor from './KeyValueEditor.vue'
import ListEditor from './ListEditor.vue'
import MessageField from './MessageField.vue'
import PostPicker from './PostPicker.vue'
import RulesEditor from './RulesEditor.vue'
import TemplateParams from './TemplateParams.vue'
import { doctypeFields } from './api'
import FieldPicker from '@/components/Automation/FieldPicker.vue'
import LinkField from '@/components/Common/LinkField.vue'
import { translate as __ } from '@/translation'

const props = defineProps({
  field: { type: Object, required: true },
  modelValue: { type: [String, Number, Boolean, Array, Object], default: null },
  config: { type: Object, default: () => ({}) },
})

const emit = defineEmits(['update:modelValue'])

const linked = createResource({url:'onechat.automation.flows.linked_conversation_flows'})
watch(()=>props.field.type,type=>{if(type==='chat_flow')linked.fetch()},{immediate:true})
const linkedOptions=computed(()=>{
  const rows=(linked.data||[]).map(row=>({label:row.flow_name||row.name,value:row.name,description:__('Published v{0}').format(row.version)}))
  if(props.modelValue&&!rows.some(r=>r.value===props.modelValue))rows.unshift({label:String(props.modelValue),value:props.modelValue,description:__('Unavailable — choose another published flow')})
  return rows
})

const voiceDays = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const LINKS = {
  voice_flow: 'OneChat Flow',
  legacy_ivr: 'OneChat IVR Flow',
  form: 'WhatsApp Flow',
  label: 'OneChat Label',
  chat_link: 'OneChat Chat Link',
  team: 'OneChat Team',
  account: 'OneChat Account',
  ai_model: 'OneChat AI Model',
}

const LINK_FILTERS = {
  voice_flow: { trigger_type: 'WhatsApp Call', is_active: 1, published_version: ['>', 0] },
  legacy_ivr: { published_version: ['>', 0] },
  ai_model: { enabled: 1 },
}

function variableToken(name) {
  return props.field.scope === 'records' ? `{{records.${name}.name}}` : `{{answers.${name}}}`
}

function slug(value) {
  return String(value || '')
    .toLowerCase()
    .replace(/[^a-z0-9_]+/g, '_')
    .replace(/^_+/, '')
}

const description = computed(() => (props.field.description ? __(props.field.description) : ''))

const NOTHING = '__nothing__'
const OTHER = '__other__'
const lists = inject('flowLists', ref([]))
const pickedList = computed(() => lists.value.find((row) => row.token === props.config.list) || null)
const typingList = ref(false)
const customList = computed(() => typingList.value || (!!props.config.list && !pickedList.value))

const listSources = computed(() => [
  ...lists.value.map((row) => ({ label: row.label, value: row.token })),
  { label: __('Other (type a variable)'), value: OTHER },
])

function pickList(value) {
  typingList.value = value === OTHER
  update(value === OTHER ? '' : value)
}

const listFields = computed(() => {
  const fields = (pickedList.value?.fields || []).filter((row) => row.number)
  const options = [{ label: __('Nothing'), value: NOTHING }, ...fields.map((row) => ({ label: __(row.label), value: row.fieldname }))]
  if (props.modelValue && !options.some((row) => row.value === props.modelValue)) {
    options.push({ label: props.modelValue, value: props.modelValue })
  }
  return options
})

const rowVariables = computed(() =>
  props.field.rowVariables
    ? (pickedList.value?.fields || []).map((row) => ({ group: 'Each item', label: row.label, token: `{{row.${row.fieldname}}}` }))
    : [],
)

const SEPARATORS = { comma: ', ', semicolon: '; ', dot: ' · ' }

const preview = computed(() => {
  if (!props.field.preview || !props.modelValue || !pickedList.value) return ''
  const fields = Object.fromEntries((pickedList.value.fields || []).map((row) => [row.fieldname, __(row.label)]))
  const rows = pickedList.value.sample || [{}]
  const lines = rows.map((row) =>
    String(props.modelValue).replace(/\{\{\s*([\w.]+)\s*\}\}/g, (token, path) => {
      const field = path.startsWith('row.') ? path.slice(4) : null
      if (field && row[field] !== undefined) return row[field]
      return `‹${field ? fields[field] || field : path}›`
    }),
  )
  return lines.join(SEPARATORS[props.config.separator] || '\n')
})

const options = computed(() =>
  (typeof props.field.options === 'function' ? props.field.options(props.config) : props.field.options || []).map((option) =>
    typeof option === 'string' ? { label: option, value: option } : { label: __(option.label), value: option.value },
  ),
)

const tableDoctype = ref('')

watch(
  () => (props.field.tableKey ? [props.config[props.field.doctypeKey], props.config[props.field.tableKey]] : []),
  async ([parent, table] = []) => {
    tableDoctype.value = ''
    if (!parent || !table) return
    try {
      tableDoctype.value = (await doctypeFields(parent)).find((row) => row.fieldname === table)?.options || ''
    } catch {
      tableDoctype.value = ''
    }
  },
  { immediate: true },
)

const valuesDoctype = computed(() => {
  if (props.field.tableKey) return tableDoctype.value
  if (props.field.doctypeOf) return props.field.doctypeOf(props.config)
  return props.field.fixedDoctype || (props.field.doctypeKey ? props.config[props.field.doctypeKey] || '' : '')
})

function update(value) {
  if (props.field.type === 'number') {
    emit('update:modelValue', value === '' || value === null ? '' : Number(value))
    return
  }
  if (props.field.type === 'switch') {
    emit('update:modelValue', value ? 1 : 0)
    return
  }

  emit('update:modelValue', value ?? '')
}
</script>
