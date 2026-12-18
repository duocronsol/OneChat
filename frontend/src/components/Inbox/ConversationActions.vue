<template>
  <Button
    v-if="actions.length || issue"
    variant="ghost"
    icon="lucide-zap"
    :label="__('Conversation actions')"
    :tooltip="__('Conversation actions')"
    @click="openMenu"
  />
  <ResponsiveDialog v-model:open="open" :title="selected ? __(selected.label) : __('Conversation actions')" size="md">
    <template #default>
      <div class="flex flex-col gap-3">
        <ErrorMessage :message="error" />
        <template v-if="!selected">
          <p v-if="!actions.length" class="text-sm text-ink-gray-5">{{ __('No actions are available for your permissions and this conversation assignment.') }}</p>
          <Button v-for="action in actions" :key="action.key" variant="subtle" :label="__(action.label)" @click="choose(action)" />
        </template>
        <template v-else-if="result">
          <div class="rounded-4 border border-outline-gray-1 p-3 text-sm text-ink-gray-8">
            <p class="font-medium">{{ __('Action completed') }}</p>
            <p v-if="result.reference">{{ __('Reference') }}: {{ result.reference }}</p>
            <p v-if="result.subject">{{ result.subject }}</p>
            <p v-if="result.status">{{ __('Status') }}: {{ result.status }}</p>
            <p v-if="result.priority">{{ __('Priority') }}: {{ result.priority }}</p>
          </div>
        </template>
        <template v-else>
          <FormControl
            v-for="field in selected.fields"
            :key="field.key"
            v-model="values[field.key]"
            :type="field.max_length > 140 ? 'textarea' : 'text'"
            :label="__(field.label)"
            :required="field.required"
            :maxlength="field.max_length"
            :disabled="busy"
          />
          <p class="text-xs text-ink-gray-5">{{ __('Actions use your existing permissions and are recorded in the action log.') }}</p>
        </template>
      </div>
    </template>
    <template #actions>
      <div class="flex justify-end gap-2">
        <Button variant="subtle" :label="__('Close')" :disabled="busy" @click="open = false" />
        <Button v-if="selected && !result" variant="solid" :label="__('Run action')" :loading="busy" :disabled="busy || !valid" @click="execute" />
        <Button v-if="result" variant="subtle" :label="__('More actions')" @click="openMenu" />
      </div>
    </template>
  </ResponsiveDialog>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'

const props = defineProps({ contact: { type: String, default: '' }, issue: { type: String, default: '' } })
const emit = defineEmits(['completed'])
const API = 'onechat.inbox.conversation_actions'
const actions = ref([])
const open = ref(false)
const selected = ref(null)
const values = ref({})
const busy = ref(false)
const error = ref('')
const result = ref(null)
let generation = 0
let requestId = ''

const valid = computed(() => selected.value?.fields.every((field) => {
  const value = values.value[field.key]?.trim() || ''
  return (!field.required || value) && value.length <= field.max_length
}))

async function load() {
  const id = ++generation
  actions.value = []
  open.value = false
  selected.value = null
  values.value = {}
  result.value = null
  error.value = ''
  busy.value = false
  try {
    const rows = await call(`${API}.available`, props.issue ? { issue: props.issue } : { contact: props.contact })
    if (id === generation) actions.value = rows || []
  } catch {
    // The action menu is optional; failures must not prevent opening a chat.
  }
}

function openMenu() {
  if (busy.value) return
  selected.value = null
  result.value = null
  error.value = ''
  open.value = true
}

function choose(action) {
  if (busy.value) return
  selected.value = action
  values.value = Object.fromEntries(action.fields.map((field) => [field.key, '']))
  requestId = crypto.randomUUID()
  result.value = null
  error.value = ''
}

async function execute() {
  if (busy.value || !valid.value || !selected.value) return
  const id = generation
  const contact = props.contact
  busy.value = true
  error.value = ''
  try {
    const data = await call(`${API}.execute`, {
      ...(props.issue ? { issue: props.issue } : { contact }), key: selected.value.key, payload: JSON.stringify(values.value), request_id: requestId,
    })
    if (id !== generation) return
    result.value = data
    emit('completed', data)
  } catch (err) {
    if (id === generation) error.value = errorMessage(err)
  } finally {
    if (id === generation) busy.value = false
  }
}

watch(() => [props.contact, props.issue], load, { immediate: true })
</script>
