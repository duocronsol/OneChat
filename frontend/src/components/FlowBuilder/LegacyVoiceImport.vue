<template>
  <ResponsiveDialog v-model:open="open" :title="__('Import legacy IVR')" size="lg">
    <div class="flex flex-col gap-3">
      <p class="text-sm text-ink-gray-6">{{ __('Create an inactive copy in the unified Flow Builder. The legacy flow, its revisions and account routing stay unchanged.') }}</p>
      <FormControl v-model="selected" type="select" :label="__('Legacy IVR flow')" :options="options" />
      <FormControl v-model="name" :label="__('New flow name')" />
      <ErrorMessage :message="error" />
      <Button variant="solid" :label="__('Create inactive copy')" :loading="busy" :disabled="!selected || !name.trim()" @click="importFlow" />
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import { ref, computed, watch } from 'vue'
import { Button, FormControl, ErrorMessage, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const open = defineModel('open', { type: Boolean, default: false })
const emit = defineEmits(['imported'])
const rows = ref([]), selected = ref(''), name = ref(''), error = ref(''), busy = ref(false)
const options = computed(() => [{ label: __('Select a flow'), value: '' }, ...rows.value.map(row => ({label: row.flow_name, value:row.name}))])
watch(open, async value => {
  if (!value) return
  selected.value = ''; name.value = ''; error.value = ''; rows.value = []
  try { rows.value = await call('onechat.calling.unified_api.legacy_choices') || [] }
  catch (err) { error.value = errorMessage(err) }
})
watch(selected, value => { const row = rows.value.find(row => row.name === value); name.value = row ? row.flow_name + ' (unified)' : '' })
async function importFlow() {
  if (busy.value) return
  busy.value = true; error.value = ''
  try {
    const draft = await call('onechat.calling.unified_api.import_draft', { name: selected.value })
    const saved = await call('onechat.automation.flows.save_flow', { flow_data: { flow_name: name.value.trim(), category: 'Customer Service', is_active: 0, trigger_type: draft.trigger_type, graph_json: JSON.stringify(draft.graph) } })
    open.value = false
    emit('imported', saved.name)
  } catch (err) { error.value = errorMessage(err) }
  finally { busy.value = false }
}
</script>
