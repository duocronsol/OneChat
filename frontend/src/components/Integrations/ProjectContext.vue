<template>
  <section v-if="enabled && (rows.length || error)" class="flex flex-col gap-2">
    <div class="flex items-center justify-between">
      <h3 class="flex items-center gap-1.5 text-sm font-medium text-ink-gray-7"><span class="lucide-folder-kanban size-4" aria-hidden="true" />{{ __('Customer projects') }}</h3>
      <Button size="sm" variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh')" :loading="loading" @click="load(true)" />
    </div>
    <ErrorMessage :message="error" />
    <div v-for="row in rows" :key="row.name" class="flex flex-col gap-2 rounded-4 border border-outline-gray-1 p-3">
      <div class="flex items-center gap-2">
        <a class="min-w-0 flex-1 truncate text-sm font-medium hover:underline" :href="'/app/project/' + encodeURIComponent(row.name)" target="_blank" rel="noopener">{{ row.project_name || row.name }}</a>
        <Badge size="sm">{{ row.status }}</Badge>
      </div>
      <p class="text-xs text-ink-gray-5">{{ row.name }} · {{ row.percent_complete || 0 }}%</p>
      <Button variant="subtle" size="sm" :label="selected === row.name ? __('Hide tasks') : __('View tasks')" @click="toggle(row.name)" />
      <template v-if="selected === row.name">
        <p v-if="!tasks.length && !taskLoading" class="text-xs text-ink-gray-5">{{ __('No visible tasks') }}</p>
        <a v-for="task in tasks" :key="task.name" :href="'/app/task/' + encodeURIComponent(task.name)" target="_blank" rel="noopener" class="flex flex-col gap-1 rounded-3 p-1.5 hover:bg-surface-gray-1">
          <span class="truncate text-sm">{{ task.subject }}</span>
          <span class="text-xs text-ink-gray-5">{{ task.name }} · {{ task.status }}</span>
        </a>
        <Button v-if="taskMore" size="sm" :loading="taskLoading" :label="__('More tasks')" @click="loadTasks(false)" />
      </template>
    </div>
    <Button v-if="more" size="sm" :loading="loading" :label="__('More projects')" @click="load(false)" />
  </section>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { Badge, Button, ErrorMessage, call } from 'frappe-ui'
import { activeIntegrations } from '@/data/integrations'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ contact: { type: String, required: true } })
const enabled = computed(() => activeIntegrations.value.some(row => row.name === 'erpnext'))
const rows = ref([]), loading = ref(false), more = ref(false), error = ref('')
const selected = ref(''), tasks = ref([]), taskMore = ref(false), taskLoading = ref(false)
let offset = 0, taskOffset = 0, generation = 0, taskGeneration = 0
async function load(reset) {
  if (!reset && loading.value) return
  const id = ++generation
  if (reset) { rows.value = []; offset = 0; more.value = false; selected.value = ''; ++taskGeneration; tasks.value = []; taskLoading.value = false }
  if (!enabled.value || !props.contact) return
  loading.value = true; error.value = ''
  try {
    const result = await call('onechat.integrations.projects.projects', { contact: props.contact, start: offset })
    if (id !== generation) return
    rows.value.push(...result.rows); more.value = result.has_more; offset = result.next_start
  } catch (err) { if (id === generation) error.value = errorMessage(err) }
  finally { if (id === generation) loading.value = false }
}
function toggle(name) {
  if (selected.value === name) { selected.value = ''; ++taskGeneration; taskLoading.value = false; return }
  selected.value = name; loadTasks(true)
}
async function loadTasks(reset) {
  if (!reset && taskLoading.value) return
  const id = ++taskGeneration
  if (reset) { tasks.value = []; taskOffset = 0; taskMore.value = false }
  taskLoading.value = true; error.value = ''
  try {
    const data = await call('onechat.integrations.projects.tasks', { contact: props.contact, project: selected.value, start: taskOffset })
    if (id !== taskGeneration) return
    tasks.value.push(...data.rows); taskMore.value = data.has_more; taskOffset = data.next_start
  } catch (err) { if (id === taskGeneration) error.value = errorMessage(err) }
  finally { if (id === taskGeneration) taskLoading.value = false }
}
watch([enabled, () => props.contact], () => load(true), { immediate: true })
</script>
