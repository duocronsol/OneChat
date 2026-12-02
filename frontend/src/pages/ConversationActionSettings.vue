<template>
  <AppHeader :title="__('Conversation actions')" />
  <div class="mx-auto flex w-full max-w-4xl flex-col gap-3 overflow-auto p-4 sm:p-6">
    <p class="text-sm text-ink-gray-6">{{ __('Enable actions for agents in the conversation toolbar. An optional role restricts access further; ordinary Frappe document permissions always apply.') }}</p>
    <ErrorMessage :message="error" />
    <Skeleton v-if="loading" class="h-32 w-full" />
    <div v-for="row in rows" :key="row.key" class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4">
      <div class="flex items-center justify-between gap-3">
        <div>
          <h3 class="text-base font-medium text-ink-gray-9">{{ __(row.default_label) }}</h3>
          <p class="text-xs text-ink-gray-5">{{ row.key }}</p>
        </div>
        <Switch v-model="row.enabled" :label="__('Enabled')" :disabled="!!saving" />
      </div>
      <FormControl v-model="row.label" :label="__('Display label')" :disabled="!!saving" />
      <div>
        <p class="mb-1 text-xs text-ink-gray-6">{{ __('Required role (optional)') }}</p>
        <LinkField v-model="row.role" doctype="Role" />
      </div>
      <div class="flex justify-end">
        <Button variant="solid" :label="__('Save action')" :disabled="!!saving || !row.label.trim()" :loading="saving === row.key" @click="save(row)" />
      </div>
    </div>
  </div>
</template>

<script setup>
import { onMounted, ref } from 'vue'
import { Button, ErrorMessage, FormControl, Skeleton, Switch, call, toast } from 'frappe-ui'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import LinkField from '@/components/Common/LinkField.vue'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const API = 'onechat.inbox.conversation_actions'
const rows = ref([])
const error = ref('')
const loading = ref(false)
const saving = ref('')
async function load() {
  loading.value = true
  try { rows.value = await call(API + '.settings') } catch (err) { error.value = errorMessage(err) } finally { loading.value = false }
}
async function save(row) {
  if (saving.value) return
  saving.value = row.key; error.value = ''
  try {
    const result = await call(API + '.save_setting', { key: row.key, label: row.label, enabled: row.enabled ? 1 : 0, role: row.role || '' })
    Object.assign(row, result.find(item => item.key === row.key))
    toast.success(__('Action saved'))
  } catch (err) { error.value = errorMessage(err) } finally { saving.value = '' }
}
onMounted(load)
</script>
