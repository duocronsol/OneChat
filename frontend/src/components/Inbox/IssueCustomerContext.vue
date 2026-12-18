<template>
  <div class="space-y-4">
    <div class="flex items-center gap-3">
      <Avatar :label="detail.contact_name || detail.contact" size="xl" />
      <div class="min-w-0 flex-1">
        <p class="truncate font-medium text-ink-gray-9">{{ detail.contact_name }}</p>
        <p v-if="detail.mobile_no" class="text-xs text-ink-gray-5">{{ detail.mobile_no }}</p>
      </div>
      <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh customer details')" :loading="loading" @click="load" />
    </div>
    <ErrorMessage :message="error" />
    <Skeleton v-if="loading" class="h-12 w-full" />
    <template v-else-if="loaded">
      <section class="space-y-2">
        <h3 class="text-sm font-medium">{{ __('Linked customer records') }}</h3>
        <p v-if="!links.length" class="text-xs text-ink-gray-5">{{ __('No accessible linked customer records.') }}</p>
        <a v-for="item in links" :key="item.doctype + item.name" :href="deskUrl(item.doctype, item.name)" target="_blank" rel="noopener noreferrer" class="flex items-center gap-2 rounded-md border p-2 text-sm hover:bg-surface-gray-2">
          <span class="lucide-contact size-4 shrink-0" aria-hidden="true" />
          <span class="min-w-0 flex-1 truncate">{{ item.name }}<span class="block text-xs text-ink-gray-5">{{ __(item.doctype) }}</span></span>
          <span class="lucide-external-link size-3 shrink-0" aria-hidden="true" />
        </a>
      </section>
      <section v-if="tickets.reason !== 'unavailable'" class="space-y-2 border-t pt-3">
        <h3 class="text-sm font-medium">{{ __('Helpdesk tickets') }}</h3>
        <p v-if="!tickets.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(tickets, __('No visible tickets.')) }}</p>
        <a v-for="item in tickets.rows" :key="item.name" :href="deskUrl('HD Ticket',item.name)" target="_blank" rel="noopener noreferrer" class="block rounded-md border p-2 hover:bg-surface-gray-2">
          <p class="break-words text-sm font-medium">{{ item.subject || item.name }}</p>
          <p class="mt-1 text-xs text-ink-gray-5">{{ item.name }}</p>
          <div class="mt-1 flex flex-wrap gap-1"><Badge :label="item.status" /><Badge v-if="item.priority" :label="item.priority" variant="outline" /></div>
        </a>
        <Button v-if="tickets.has_more" class="w-full" variant="subtle" :label="__('More tickets')" :disabled="paging" @click="more('tickets')" />
      </section>
      <section v-if="projects.reason !== 'unavailable'" class="space-y-2 border-t pt-3">
        <h3 class="text-sm font-medium">{{ __('Projects and tasks') }}</h3>
        <p v-if="!projects.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(projects, __('No visible projects.')) }}</p>
        <div v-for="item in projects.rows" :key="item.name" class="space-y-2 rounded-md border p-2">
          <a :href="deskUrl('Project', item.name)" target="_blank" rel="noopener noreferrer" class="block break-words font-medium hover:underline">{{ item.project_name || item.name }}</a>
          <div class="flex flex-wrap items-center gap-2 text-xs"><Badge :label="item.status" /><span v-if="item.percent_complete != null" class="text-ink-gray-5">{{ item.percent_complete }}%</span></div>
          <Button variant="subtle" class="w-full" :icon="project === item.name ? 'lucide-chevron-up' : 'lucide-chevron-down'" :label="project === item.name ? __('Hide tasks') : __('View tasks')" @click="toggleTasks(item.name)" />
          <template v-if="project === item.name">
            <Skeleton v-if="taskLoading && !tasks.rows.length" class="h-10 w-full" />
            <p v-else-if="!tasks.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(tasks, __('No visible tasks.')) }}</p>
            <a v-for="task in tasks.rows" :key="task.name" :href="deskUrl('Task',task.name)" target="_blank" rel="noopener noreferrer" class="block rounded-md bg-surface-gray-2 p-2 hover:underline">
              <p class="break-words font-medium">{{ task.subject || task.name }}</p><p class="text-xs text-ink-gray-5">{{ task.name }} · {{ task.status }}</p>
              <Badge v-if="task.priority" :label="task.priority" variant="outline" />
            </a>
            <Button v-if="tasks.has_more" :label="__('More tasks')" :loading="taskLoading" @click="loadTasks(false)" />
          </template>
        </div>
        <Button v-if="projects.has_more" class="w-full" variant="subtle" :label="__('More projects')" :disabled="paging" @click="more('projects')" />
      </section>
    </template>
  </div>
</template>

<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { Avatar, Badge, Button, ErrorMessage, Skeleton, call } from 'frappe-ui'
import { translate as __ } from '@/translation'

const props = defineProps({ issue: {type:String, required:true}, detail: {type:Object, required:true}, revision: Number })
const api = 'onechat.inbox.issue_workspace.'
const empty = () => ({rows:[], has_more:false, next_start:0, reason:''})
const links = ref([]), tickets = ref(empty()), projects = ref(empty()), tasks = ref(empty())
const error = ref(''), loading = ref(false), loaded = ref(false), paging = ref(false)
const project = ref(''), taskLoading = ref(false)
let generation = 0, taskGeneration = 0
const deskUrl = (doctype, name) => '/app/' + String(doctype).toLowerCase().replace(/ /g, '-') + '/' + encodeURIComponent(name)
function emptyText(page, fallback) {
  if (page.reason === 'permission') return __('You do not have permission to read these records.')
  if (page.reason === 'unlinked') return __('No accessible customer relationship is linked.')
  return fallback
}
async function load() {
  const id = ++generation
  ++taskGeneration
  links.value = []; tickets.value = empty(); projects.value = empty(); tasks.value = empty()
  project.value = ''; paging.value = false; taskLoading.value = false; loaded.value = false
  error.value = ''; loading.value = true
  try {
    const data = await call(api + 'customer_context', {name:props.issue})
    if (id !== generation) return
    links.value = data.links || []
    tickets.value = data.ticket_page || {...empty(),rows:data.tickets || []}
    projects.value = data.project_page || {...empty(),rows:data.projects || []}
    loaded.value = true
  } catch {
    if (id === generation) error.value = __('Could not load customer details. Refresh to try again.')
  } finally { if (id === generation) loading.value = false }
}
function append(target, data) {
  const merged = new Map([...target.rows, ...(data.rows || [])].map(row => [row.name,row]))
  return {...data, rows: [...merged.values()]}
}
async function more(section) {
  if (paging.value) return
  const id = generation, target = section === 'tickets' ? tickets : projects
  paging.value = true; error.value = ''
  try {
    const data = await call(api + 'customer_context_page', {name:props.issue, section, start:target.value.next_start})
    if (id === generation) target.value = data.reason ? data : append(target.value, data)
  } catch { if (id === generation) { target.value = empty(); error.value = __('Could not verify access. Refresh customer details.') } }
  finally { if (id === generation) paging.value = false }
}
function toggleTasks(name) {
  if (project.value === name) {
    ++taskGeneration; project.value = ''; tasks.value = empty(); taskLoading.value = false
  } else { project.value = name; void loadTasks(true) }
}
async function loadTasks(reset) {
  if (!reset && taskLoading.value) return
  const id = ++taskGeneration, g = generation, name = project.value
  if (reset) tasks.value = empty()
  taskLoading.value = true; error.value = ''
  try {
    const data = await call(api + 'customer_context_page', {name:props.issue,section:'tasks',project:name,start:tasks.value.next_start})
    if (g === generation && id === taskGeneration) tasks.value = data.reason ? data : append(tasks.value,data)
  } catch { if (g === generation && id === taskGeneration) { tasks.value = empty(); error.value = __('Could not verify task access.') } }
  finally { if (g === generation && id === taskGeneration) taskLoading.value = false }
}
watch(() => [props.issue, props.revision], load, {immediate:true})
onBeforeUnmount(() => { ++generation; ++taskGeneration })
</script>
