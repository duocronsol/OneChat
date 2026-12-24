<template>
  <section class="border-b border-outline-gray-2 pb-6 pt-6">
    <div class="flex items-center justify-between gap-2">
      <h3 class="text-base font-semibold">{{ __('Issue conversation retention') }}</h3>
      <Button :label="__('Save policy')" :disabled="!dirty || busy" :loading="busy" @click="save" />
    </div>
    <p class="mt-1 text-sm text-ink-gray-6">
      {{
        __(
          'Only verified, resolved issues are eligible. Archiving keeps conversation history searchable; purging removes content permanently.',
        )
      }}
    </p>
    <ErrorMessage :message="error" />
    <div class="divide-y divide-outline-gray-1">
      <SettingsRow :title="__('Automatically archive resolved issues')"
        ><Switch v-model="form.issue_auto_archive" :disabled="busy"
      /></SettingsRow>
      <SettingsRow :title="__('Archive days after resolution')"
        ><FormControl v-model="form.issue_archive_days" type="number" :min="1" :max="3650" class="w-24" :disabled="busy"
      /></SettingsRow>
      <SettingsRow :title="__('Allow agents to archive their own resolved issues')"
        ><Switch v-model="form.issue_manual_archive" :disabled="busy"
      /></SettingsRow>
      <SettingsRow
        :title="__('Automatically purge archived issues')"
        :description="__('Disabled by default. Retention holds are respected. Purging cannot be undone.')"
        ><Switch v-model="form.issue_auto_purge" :disabled="busy"
      /></SettingsRow>
      <SettingsRow :title="__('Purge days after archival')"
        ><FormControl v-model="form.issue_purge_days" type="number" :min="30" :max="3650" class="w-24" :disabled="busy"
      /></SettingsRow>
    </div>
  </section>
</template>
<script setup>
import { computed, onMounted, reactive, ref } from 'vue'
import { Button, ErrorMessage, FormControl, SettingsRow, Switch, call, toast } from 'frappe-ui'
import { useUI } from '@/stores/ui'
import { translate as __ } from '@/translation'
const ui = useUI(),
  busy = ref(true),
  error = ref(''),
  saved = ref(null)
const form = reactive({
  issue_auto_archive: true,
  issue_archive_days: 7,
  issue_manual_archive: true,
  issue_auto_purge: false,
  issue_purge_days: 365,
})
const values = computed(() => Object.fromEntries(Object.entries(form).map(([k, v]) => [k, Number(v)])))
const dirty = computed(() => saved.value !== null && JSON.stringify(values.value) !== JSON.stringify(saved.value))
function apply(data) {
  for (const key of Object.keys(form)) form[key] = key.endsWith('_days') ? Number(data[key]) : !!data[key]
  saved.value = { ...values.value }
}
async function load() {
  busy.value = true
  try {
    apply(await call('onechat.inbox.issue_retention.get_policy'))
  } catch {
    error.value = __('Could not load issue retention policy')
  } finally {
    busy.value = false
  }
}
async function persist() {
  busy.value = true
  error.value = ''
  try {
    apply(await call('onechat.inbox.issue_retention.save_policy', { values: values.value }))
    toast.success(__('Issue retention policy saved'))
  } catch (e) {
    error.value = e?.messages?.[0] || __('Could not save issue retention policy')
  } finally {
    busy.value = false
  }
}
function save() {
  if (form.issue_auto_purge) {
    ui.confirm({
      title: __('Enable permanent purging?'),
      message: __('Eligible archived issue content will be permanently removed once the retention period expires.'),
      action: __('Save policy'),
      theme: 'red',
      onConfirm: persist,
    })
  } else void persist()
}
onMounted(load)
</script>
