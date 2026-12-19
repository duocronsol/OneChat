<template>
  <div class="space-y-4">
    <div class="flex items-center gap-3">
      <Avatar :label="detail.contact_name || detail.contact" size="xl" />
      <div class="min-w-0 flex-1">
        <p class="truncate font-semibold text-ink-gray-9" :title="detail.contact_name">{{ detail.contact_name }}</p>
        <p v-if="detail.mobile_no" class="text-xs text-ink-gray-5">{{ detail.mobile_no }}</p>
        <p v-if="detail.issue_last_message_at" class="mt-0.5 text-xs text-ink-gray-5">{{ __('Last message') }} · {{ timeAgo(detail.issue_last_message_at) }}</p>
      </div>
      <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh customer details')" :loading="loading || insightsLoading" @click="load" />
    </div>

    <ErrorMessage :message="error" />
    <div v-if="insightsLoading" class="grid grid-cols-2 gap-2">
      <Skeleton v-for="i in 4" :key="i" class="h-24 w-full rounded-lg" />
    </div>
    <section v-else-if="metricCards.length" class="space-y-2" :aria-label="__('Customer overview')">
      <div class="flex items-center justify-between gap-2">
        <h3 class="text-sm font-semibold text-ink-gray-9">{{ __('Overview') }}</h3>
        <span class="text-[11px] text-ink-gray-5">{{ __('Visible to you') }}</span>
      </div>
      <div class="grid grid-cols-2 gap-2">
        <IssueMetricCard v-for="card in metricCards" :key="card.key" :label="card.label" :value="card.value" :caption="card.caption" :icon="card.icon" @select="goTo(card.key)" />
      </div>
      <div v-if="insights.conversations?.total" class="rounded-lg border border-outline-gray-1 p-3">
        <div class="mb-2 flex items-center justify-between gap-2">
          <span class="text-xs font-medium text-ink-gray-7">{{ __('Conversation status') }}</span>
          <span class="text-xs font-semibold tabular-nums text-ink-gray-9">{{ resolutionPercent }}% {{ __('resolved') }}</span>
        </div>
        <IssueStatusBreakdown :summary="insights.conversations" />
      </div>
    </section>
    <ErrorMessage v-if="insightsError" :message="insightsError" />

    <Skeleton v-if="loading" class="h-12 w-full" />
    <template v-else-if="loaded">
      <section v-if="links.length" class="space-y-2">
        <h3 class="text-xs font-medium text-ink-gray-5">{{ __('Linked customer records') }}</h3>
        <div class="flex flex-wrap gap-1.5">
          <a v-for="item in links" :key="item.doctype+item.name" :href="deskUrl(item.doctype,item.name)" :title="item.doctype+' · '+item.name" target="_blank" rel="noopener noreferrer" class="flex min-w-0 max-w-full items-center gap-1.5 rounded-md border border-outline-gray-1 px-2 py-1.5 text-xs text-ink-gray-7 hover:bg-surface-gray-2">
            <span class="lucide-contact size-3.5 shrink-0" aria-hidden="true" />
            <span class="truncate">{{ __(item.doctype) }} · {{ item.name }}</span><span class="lucide-external-link size-3 shrink-0 text-ink-gray-5" aria-hidden="true" />
          </a>
        </div>
      </section>
      <p v-else-if="tickets.reason === 'unlinked' || projects.reason === 'unlinked'" class="rounded-lg border border-outline-gray-1 p-2.5 text-xs text-ink-gray-5">{{ __('Link an accessible customer record to see its tickets, projects and tasks.') }}</p>

      <section v-if="showSection(tickets)" ref="ticketsSection" class="space-y-2.5 rounded-lg border border-outline-gray-1 p-3" :aria-label="__('Helpdesk tickets')">
        <div class="flex items-center gap-2">
          <span class="lucide-headset size-4 text-ink-gray-6" aria-hidden="true" />
          <h3 class="min-w-0 flex-1 font-semibold text-ink-gray-9">{{ __('Helpdesk tickets') }}</h3>
          <span v-if="insights.tickets" class="rounded-md bg-surface-gray-2 px-2 py-0.5 text-xs font-semibold tabular-nums">{{ insights.tickets.total }}</span>
        </div>
        <IssueStatusBreakdown :summary="insights.tickets" />
        <p v-if="!tickets.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(tickets, __('No visible tickets.')) }}</p>
        <div v-else class="space-y-0.5 border-t border-outline-gray-1 pt-1">
          <a v-for="item in displayedTickets" :key="item.name" :href="deskUrl('HD Ticket',item.name)" target="_blank" rel="noopener noreferrer" class="block rounded-md px-1.5 py-2 hover:bg-surface-gray-1">
            <div class="flex items-start gap-1.5">
              <p class="min-w-0 flex-1 line-clamp-2 text-xs font-medium text-ink-gray-9">{{ item.subject || item.name }}</p>
              <span class="lucide-external-link mt-0.5 size-3 shrink-0 text-ink-gray-5" aria-hidden="true" />
            </div>
            <div class="mt-1 flex flex-wrap items-center gap-1.5">
              <span class="mr-auto text-[11px] text-ink-gray-5">{{ item.name }}</span>
              <Badge v-if="item.status" :theme="statusMeta(item.status).theme" :label="__(item.status)" size="sm" />
              <Badge v-if="item.priority" :label="__(item.priority)" variant="outline" size="sm" />
            </div>
          </a>
        </div>
        <Button v-if="tickets.rows.length > 3 || tickets.has_more" class="w-full" variant="ghost" size="sm" :icon-right="allTickets ? 'lucide-chevron-up' : 'lucide-chevron-down'" :label="allTickets ? __('Show recent tickets') : __('View all tickets')" @click="allTickets = !allTickets" />
        <Button v-if="allTickets && tickets.has_more" class="w-full" variant="subtle" :label="__('Load more tickets')" :loading="paging" @click="more('tickets')" />
      </section>

      <section v-if="showSection(projects)" ref="projectsSection" class="space-y-3 rounded-lg border border-outline-gray-1 p-3" :aria-label="__('Projects and tasks')">
        <div class="flex items-center gap-2">
          <span class="lucide-folder-kanban size-4 text-ink-gray-6" aria-hidden="true" />
          <h3 class="min-w-0 flex-1 font-semibold text-ink-gray-9">{{ __('Projects') }}</h3>
          <span v-if="insights.projects" class="rounded-md bg-surface-gray-2 px-2 py-0.5 text-xs font-semibold tabular-nums">{{ insights.projects.total }}</span>
        </div>
        <IssueStatusBreakdown :summary="insights.projects" />
        <div v-if="insights.tasks" class="space-y-2 border-t border-outline-gray-1 pt-3">
          <div class="flex items-center justify-between gap-2">
            <h4 class="text-xs font-medium text-ink-gray-7">{{ __('Tasks') }}</h4>
            <span class="text-xs font-semibold tabular-nums">{{ taskCompletion }}</span>
          </div>
          <IssueStatusBreakdown :summary="insights.tasks" />
        </div>
        <p v-else-if="insights.tasks_per_project" class="text-xs text-ink-gray-5">{{ __('Task summaries are available per project.') }}</p>
        <p v-if="!projects.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(projects, __('No visible projects.')) }}</p>
        <div v-for="item in displayedProjects" :key="item.name" class="space-y-2 rounded-lg border border-outline-gray-1 p-2.5">
          <div class="flex items-start gap-2">
            <a :href="deskUrl('Project',item.name)" target="_blank" rel="noopener noreferrer" class="min-w-0 flex-1 break-words text-xs font-semibold text-ink-gray-9 hover:underline">{{ item.project_name || item.name }} <span class="lucide-external-link inline-block size-3 text-ink-gray-5" aria-hidden="true" /></a>
            <Badge v-if="item.status" :theme="statusMeta(item.status).theme" :label="__(item.status)" size="sm" />
          </div>
          <div v-if="projectPercent(item.percent_complete) !== null" class="space-y-1">
            <div class="flex items-center justify-between text-[11px] text-ink-gray-5"><span>{{ __('Project progress') }}</span><span class="font-semibold tabular-nums text-ink-gray-9">{{ projectPercent(item.percent_complete) }}%</span></div>
            <div class="h-1.5 overflow-hidden rounded-full bg-surface-gray-2" role="progressbar" :aria-label="__('Project progress')" :aria-valuenow="projectPercent(item.percent_complete)" aria-valuemin="0" aria-valuemax="100"><div class="h-full rounded-full" :style="{width:projectPercent(item.percent_complete)+'%',backgroundColor:statusMeta(item.status).color}" /></div>
          </div>
          <Button v-if="canViewTasks" variant="subtle" class="w-full" size="sm" :icon-right="project === item.name ? 'lucide-chevron-up' : 'lucide-chevron-down'" :label="project === item.name ? __('Hide tasks') : __('View tasks')" @click="toggleTasks(item.name)" />
          <template v-if="project === item.name">
            <Skeleton v-if="taskLoading && !tasks.rows.length" class="h-10 w-full" />
            <div v-else-if="taskSummary" class="space-y-2 rounded-md bg-surface-gray-1 p-2">
              <div class="flex items-center justify-between text-xs"><span>{{ __('Visible tasks') }}</span><span class="font-semibold tabular-nums">{{ taskSummary.total }}</span></div>
              <IssueStatusBreakdown :summary="taskSummary" />
            </div>
            <p v-if="!taskLoading && !tasks.rows.length" class="text-xs text-ink-gray-5">{{ emptyText(tasks, __('No visible tasks.')) }}</p>
            <a v-for="task in tasks.rows" :key="task.name" :href="deskUrl('Task',task.name)" target="_blank" rel="noopener noreferrer" class="block rounded-md p-1.5 hover:bg-surface-gray-1">
              <p class="break-words text-xs font-medium">{{ task.subject || task.name }}</p>
              <div class="mt-1 flex flex-wrap items-center gap-1"><span class="mr-auto text-[11px] text-ink-gray-5">{{ task.name }}</span><Badge v-if="task.status" :theme="statusMeta(task.status).theme" :label="__(task.status)" size="sm" /><Badge v-if="task.priority" :label="__(task.priority)" variant="outline" size="sm" /></div>
            </a>
            <Button v-if="tasks.has_more" size="sm" :label="__('More tasks')" :loading="taskLoading" @click="loadTasks(false)" />
          </template>
        </div>
        <Button v-if="projects.rows.length > 2 || projects.has_more" class="w-full" variant="ghost" size="sm" :icon-right="allProjects ? 'lucide-chevron-up' : 'lucide-chevron-down'" :label="allProjects ? __('Show recent projects') : __('View all projects')" @click="allProjects = !allProjects" />
        <Button v-if="allProjects && projects.has_more" class="w-full" variant="subtle" :label="__('Load more projects')" :loading="paging" @click="more('projects')" />
      </section>

      <p v-if="!links.length && !showSection(tickets) && !showSection(projects) && !metricCards.length" class="text-xs text-ink-gray-5">{{ __('No customer records are available in this conversation.') }}</p>
    </template>
  </div>
</template>

<script setup>
import { computed, nextTick, onBeforeUnmount, ref, watch } from 'vue'
import { Avatar, Badge, Button, ErrorMessage, Skeleton, call } from 'frappe-ui'
import IssueMetricCard from './IssueMetricCard.vue'
import IssueStatusBreakdown from './IssueStatusBreakdown.vue'
import { completedCount, projectPercent, statusMeta } from '@/utils/issueInsight'
import { timeAgo } from '@/utils/format'
import { translate as __ } from '@/translation'

const props = defineProps({ issue: {type:String, required:true}, detail: {type:Object, required:true}, revision: Number })
const emit = defineEmits(['history'])
const api = 'onechat.inbox.issue_workspace.'
const empty = () => ({rows:[], has_more:false, next_start:0, reason:''})
const links = ref([]), tickets = ref(empty()), projects = ref(empty()), tasks = ref(empty())
const insights = ref({}), taskSummary = ref(null)
const error = ref(''), loading = ref(false), loaded = ref(false), paging = ref(false)
const insightsLoading = ref(false), insightsError = ref('')
const project = ref(''), taskLoading = ref(false), taskAllowed = ref(false)
const allTickets = ref(false), allProjects = ref(false)
const ticketsSection = ref(null), projectsSection = ref(null)
let generation = 0, taskGeneration = 0
const deskUrl = (doctype, name) => '/app/' + String(doctype).toLowerCase().replace(/ /g, '-') + '/' + encodeURIComponent(name)
const displayedTickets = computed(()=>allTickets.value ? tickets.value.rows : tickets.value.rows.slice(0,3))
const displayedProjects = computed(()=>allProjects.value ? projects.value.rows : projects.value.rows.slice(0,2))
const canViewTasks = computed(()=>Boolean(taskAllowed.value || insights.value.tasks || insights.value.tasks_per_project || insights.value.task_access))
const resolutionPercent = computed(()=>insights.value.conversations?.total ? Math.round(completedCount(insights.value.conversations,['resolved'])/insights.value.conversations.total*100) : 0)
const taskCompletion = computed(()=>insights.value.tasks ? __('{0} of {1} completed').format(completedCount(insights.value.tasks),insights.value.tasks.total) : '')
const metricCards = computed(()=>{
  const definitions = [
    ['conversations',__('Conversations'),'lucide-messages-square',s=>__('{0} resolved').format(completedCount(s,['resolved']))],
    ['tickets',__('Tickets'),'lucide-headset',s=>__('{0} resolved / closed').format(completedCount(s,['resolved','closed']))],
    ['projects',__('Projects'),'lucide-folder-kanban',s=>__('{0} completed').format(completedCount(s,['completed','complete']))],
    ['tasks',__('Tasks'),'lucide-list-checks',s=>__('{0} completed').format(completedCount(s))],
  ]
  return definitions.flatMap(([key,label,icon,caption])=>{
    const summary = insights.value[key]
    return summary && Number.isSafeInteger(summary.total) ? [{key,label,icon,value:summary.total,caption:caption(summary)}] : []
  })
})
function showSection(page) { return !['unavailable','permission','unlinked'].includes(page.reason) }
function emptyText(page, fallback) {
  if (page.reason === 'permission') return __('You do not have permission to read these records.')
  if (page.reason === 'unlinked') return __('No accessible customer relationship is linked.')
  return fallback
}
async function goTo(key) {
  if (key === 'conversations') { emit('history'); return }
  if (key === 'tickets') allTickets.value = true
  else allProjects.value = true
  await nextTick()
  const target = key === 'tickets' ? ticketsSection.value : projectsSection.value
  target?.scrollIntoView({block:'nearest',behavior:'smooth'})
}
async function loadInsights(id) {
  insightsLoading.value = true; insightsError.value = ''
  try {
    const data = await call(api + 'customer_insights', {name:props.issue})
    if (id === generation) insights.value = data || {}
  } catch {
    if (id === generation) { insights.value = {}; insightsError.value = __('Could not load customer overview.') }
  } finally { if (id === generation) insightsLoading.value = false }
}
async function load() {
  const id = ++generation
  ++taskGeneration
  links.value = []; tickets.value = empty(); projects.value = empty(); tasks.value = empty()
  insights.value = {}; taskSummary.value = null; project.value = ''; taskAllowed.value = false
  paging.value = false; taskLoading.value = false; loaded.value = false
  allTickets.value = false; allProjects.value = false
  error.value = ''; loading.value = true
  void loadInsights(id)
  try {
    const data = await call(api + 'customer_context', {name:props.issue})
    if (id !== generation) return
    links.value = data.links || []
    tickets.value = data.ticket_page || {...empty(),rows:data.tickets || []}
    projects.value = data.project_page || {...empty(),rows:data.projects || []}
    taskAllowed.value = Boolean(data.task_access)
    loaded.value = true
  } catch {
    if (id === generation) { error.value = __('Could not load customer details. Refresh to try again.'); insights.value = {}; ++generation; loading.value = false; insightsLoading.value = false }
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
    if (id === generation) {
      target.value = data.reason ? data : append(target.value, data)
      if (data.reason) { const next = {...insights.value}; delete next[section]; if (section === 'projects') { delete next.tasks; delete next.tasks_per_project; delete next.task_access; taskAllowed.value = false; project.value = ''; tasks.value = empty(); taskSummary.value = null; ++taskGeneration }; insights.value = next }
    }
  } catch { if (id === generation) { target.value = empty(); insights.value = {}; if (section === 'projects') { taskAllowed.value = false; project.value = ''; tasks.value = empty(); taskSummary.value = null; ++taskGeneration }; error.value = __('Could not verify access. Refresh customer details.') } }
  finally { if (id === generation) paging.value = false }
}
function toggleTasks(name) {
  if (project.value === name) {
    ++taskGeneration; project.value = ''; tasks.value = empty(); taskSummary.value = null; taskLoading.value = false
  } else { project.value = name; void loadTasks(true) }
}
async function loadTaskSummary(id,g,name) {
  try {
    const data = await call(api + 'project_task_insights', {name:props.issue,project:name})
    if (g === generation && id === taskGeneration) taskSummary.value = data || null
  } catch { if (g === generation && id === taskGeneration) taskSummary.value = null }
}
async function loadTasks(reset) {
  if (!reset && taskLoading.value) return
  const id = ++taskGeneration, g = generation, name = project.value
  if (reset) { tasks.value = empty(); taskSummary.value = null; void loadTaskSummary(id,g,name) }
  taskLoading.value = true; error.value = ''
  try {
    const data = await call(api + 'customer_context_page', {name:props.issue,section:'tasks',project:name,start:tasks.value.next_start})
    if (g === generation && id === taskGeneration) {
      tasks.value = data.reason ? data : append(tasks.value,data)
      if (data.reason) { taskSummary.value = null; ++taskGeneration; taskLoading.value = false; const next = {...insights.value}; delete next.tasks; delete next.task_access; delete next.tasks_per_project; taskAllowed.value = false; insights.value = next }
    }
  } catch { if (g === generation && id === taskGeneration) { tasks.value = empty(); taskSummary.value = null; ++taskGeneration; taskLoading.value = false; const next = {...insights.value}; delete next.tasks; delete next.task_access; delete next.tasks_per_project; taskAllowed.value = false; insights.value = next; error.value = __('Could not verify task access.') } }
  finally { if (g === generation && id === taskGeneration) taskLoading.value = false }
}
watch(() => [props.issue, props.revision], load, {immediate:true})
onBeforeUnmount(() => { ++generation; ++taskGeneration })
</script>
