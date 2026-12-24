<template>
  <div class="flex min-h-0 flex-col">
    <div class="flex shrink-0 items-center gap-1.5 px-3 pb-2 pt-3">
      <FormControl
        v-model="query"
        class="min-w-0 flex-1"
        type="search"
        :size="compact ? 'lg' : 'sm'"
        :placeholder="
          archiveMode
            ? __('Search archived issues and messages')
            : showInternal
            ? __('Search conversations')
            : channels.length > 1
            ? __('Search name, number, email or @username')
            : __('Search name, number or email')
        "
      >
        <template #prefix>
          <span class="lucide-search size-4 text-ink-gray-5" aria-hidden="true" />
        </template>
      </FormControl>
      <Button
        :variant="selecting ? 'subtle' : 'ghost'"
        :size="compact ? 'lg' : 'sm'"
        icon="lucide-list-checks"
        :label="selecting ? __('Stop selecting') : __('Select conversations')"
        :tooltip="selecting ? __('Stop selecting') : __('Select conversations')"
        :disabled="(!inbox.rows.length || !showExternal) && !selecting"
        @click="toggleSelecting"
      />
    </div>

    <div v-if="internalInbox.enabled" class="flex shrink-0 items-center gap-1 px-3 pb-2" role="group" :aria-label="__('Conversation type')">
      <Button
        v-for="kind in types"
        :key="kind.value"
        size="sm"
        :variant="internalInbox.type === kind.value ? 'subtle' : 'ghost'"
        :label="__(kind.label)"
        :aria-pressed="internalInbox.type === kind.value"
        @click="chooseType(kind.value)"
      />
      <span class="flex-1" />
      <Button variant="ghost" size="sm" icon="lucide-plus" :label="__('New internal conversation')" @click="newConversation" />
    </div>
    <div class="flex shrink-0 flex-wrap gap-1 px-3 pb-2" role="group" :aria-label="__('Conversation activity')">
      <Button
        v-for="filter in activityFilters"
        :key="filter.value"
        size="sm"
        :variant="inbox.activity === filter.value ? 'subtle' : 'ghost'"
        :aria-pressed="inbox.activity === filter.value"
        :label="__(filter.label)"
        @click="setActivity(filter.value)"
      />
    </div>

    <ScrollArea ref="scrollArea" class="min-h-0 flex-1" :viewport-class="compact ? 'px-1 pb-4' : 'px-1.5 pb-4'">
      <ListSkeleton v-if="!showInternal && !externalRows.length && !showIssues && inbox.loading" :rows="8" class="px-1.5" />
      <div v-else-if="!showInternal && !externalRows.length && !showIssues && showExternal && inbox.error" class="px-1.5 pt-2">
        <EmptyState compact icon="lucide-cloud-off" :title="__('Could not load conversations')" :description="inbox.error">
          <Button variant="subtle" :label="__('Try again')" @click="loadConversations()" />
        </EmptyState>
      </div>
      <div v-else-if="!showInternal && !externalRows.length && !showIssues" class="px-1.5 pt-2">
        <EmptyState compact :icon="empty.icon" :title="empty.title" :description="empty.description">
          <Button v-if="inbox.search" variant="subtle" :label="__('Clear search')" @click="query = ''" />
        </EmptyState>
      </div>
      <template v-else>
        <section v-if="showIssues" class="pt-2" :aria-label="__('Issue conversations')">
          <div class="flex items-center gap-1 px-2 pb-1">
            <button
              type="button"
              class="flex min-w-0 flex-1 items-center gap-1.5 rounded-4 px-1 py-1 text-left text-sm font-medium text-ink-gray-7 hover:bg-surface-gray-2"
              :aria-expanded="archiveMode || expanded('Issue', issueRows, activeIssue)"
              @click="toggleSection('Issue')"
            >
              <span
                :class="archiveMode || expanded('Issue', issueRows, activeIssue) ? 'lucide-chevron-down' : 'lucide-chevron-right'"
                class="size-3.5 shrink-0"
              />
              <span class="lucide-inbox size-4 shrink-0" />
              <span class="truncate">{{ __('Issue conversations') }}</span>
            </button>
            <Button
              size="sm"
              :variant="archiveMode ? 'subtle' : 'ghost'"
              icon="lucide-archive"
              :label="__('Archived')"
              :aria-pressed="archiveMode"
              @click="
                () => {
                  archiveMode = !archiveMode
                  collapsed = { ...collapsed, Issue: false }
                }
              "
            />
          </div>
          <template v-if="archiveMode || expanded('Issue', issueRows, activeIssue)">
            <div v-if="issueRows.some((r) => r.can_archive)" class="flex items-center justify-end gap-1 px-2 pb-1">
              <Button
                size="sm"
                variant="ghost"
                :label="issuePicking ? __('Cancel') : __('Select resolved')"
                @click="
                  () => {
                    issuePicking = !issuePicking
                    issuePicked = []
                  }
                "
              />
              <Button
                v-if="issuePicking"
                size="sm"
                :label="archiveMode ? __('Restore selected') : __('Archive selected')"
                :disabled="!issuePicked.length || issuesLoading"
                @click="bulkArchive"
              />
            </div>
            <div v-for="row in issueRows" :key="row.name" class="flex items-center gap-1">
              <input
                v-if="issuePicking && row.can_archive"
                class="ml-2"
                type="checkbox"
                :checked="issuePicked.includes(row.name)"
                :aria-label="row.subject || row.name"
                @change="toggleIssue(row.name)"
              />
              <RouterLink
                :to="{
                  name: 'IssueWorkspace',
                  params: { issue: row.name },
                  query: { ...route.query, from: 'inbox', archive: archiveMode ? '1' : undefined },
                }"
                class="flex min-w-0 flex-1 items-center gap-2.5 rounded-4 px-2.5 py-2.5 hover:bg-surface-gray-2"
                :class="row.name === activeIssue ? 'bg-surface-gray-3' : ''"
              >
                <Avatar :label="row.contact_name" size="lg" class="shrink-0" />
                <div class="min-w-0 flex-1">
                  <div class="flex items-center gap-1">
                    <p class="min-w-0 flex-1 truncate text-sm font-medium text-ink-gray-9">{{ row.contact_name }}</p>
                    <span class="shrink-0 text-xs text-ink-gray-5">{{ shortTime(row.issue_last_message_at || row.opened_at) }}</span>
                  </div>
                  <p class="truncate text-xs text-ink-gray-6">
                    {{ row.subject || __('Conversation') }} · {{ __(row.issue_archived ? 'Archived' : row.status) }}
                  </p>
                  <div class="flex items-center gap-1">
                    <p class="min-w-0 flex-1 truncate text-xs text-ink-gray-5">{{ row.preview }}</p>
                    <Badge v-if="row.issue_unread_count > 0" theme="green" variant="solid" size="sm">{{
                      countLabel(row.issue_unread_count)
                    }}</Badge>
                  </div>
                </div>
              </RouterLink>
            </div>
            <ListSkeleton v-if="issuesLoading && !issueRows.length" :rows="2" />
            <p v-else-if="issuesError" class="px-4 py-2 text-xs text-ink-red-7">
              {{ __('Unable to load issue conversations.') }} <button class="underline" @click="loadIssues()">{{ __('Retry') }}</button>
            </p>
            <p v-else-if="!issueRows.length" class="px-4 py-2 text-xs text-ink-gray-5">{{ __('No matching issue conversations') }}</p>
            <Button
              v-if="issuesMore"
              class="w-full"
              variant="ghost"
              size="sm"
              :label="__('Load more')"
              :loading="issuesLoading"
              @click="loadIssues(true)"
            />
          </template>
        </section>
        <section v-if="showExternal && !archiveMode" :aria-label="contactSectionLabel">
          <div v-if="showInternal || showIssues" class="flex items-center gap-1 px-2 pb-1 pt-2">
            <button
              type="button"
              class="flex min-w-0 flex-1 items-center gap-1.5 rounded-4 px-1 py-1 text-left text-sm font-medium text-ink-gray-7 hover:bg-surface-gray-2"
              :aria-expanded="expanded('External', externalRows, active)"
              @click="toggleSection('External')"
            >
              <span
                :class="expanded('External', externalRows, active) ? 'lucide-chevron-down' : 'lucide-chevron-right'"
                class="size-3.5 shrink-0"
              />
              <span class="lucide-messages-square size-4 shrink-0" /><span class="truncate">{{ contactSectionLabel }}</span>
            </button>
          </div>
          <template v-if="(!showInternal && !showIssues) || expanded('External', externalRows, active)">
            <nav class="flex flex-col gap-0.5" :aria-label="contactSectionLabel">
              <ConversationRow
                v-for="row in externalRows"
                :key="row.name"
                :row="row"
                :active="row.name === active"
                :compact="compact"
                :selectable="selecting"
                :selected="picked.has(row.name)"
                @toggle="pick(row.name)"
              />
            </nav>
            <ListSkeleton v-if="!externalRows.length && inbox.loading" :rows="3" class="px-1.5" />
            <p v-else-if="inbox.error" class="px-4 py-2 text-xs text-ink-red-7">
              {{ inbox.error }} <button class="underline" @click="loadConversations()">{{ __('Retry') }}</button>
            </p>
            <p v-else-if="!externalRows.length" class="px-4 py-2 text-xs text-ink-gray-5">{{ __('No matching contact conversations') }}</p>
            <div
              v-if="inbox.loading || inbox.hasMore"
              :ref="showInternal ? null : setSentinel"
              class="flex h-9 items-center justify-center"
            >
              <Spinner v-if="inbox.loading" class="size-4 text-ink-gray-5" />
              <Button v-else-if="inbox.hasMore" variant="ghost" size="sm" :label="__('Load more')" @click="loadMoreConversations" />
            </div>
          </template>
        </section>
        <section v-for="section in archiveMode ? [] : visibleSections" :key="section.kind" class="pt-2" :aria-label="__(section.label)">
          <div class="flex items-center gap-1 px-2 pb-1">
            <button
              type="button"
              class="flex min-w-0 flex-1 items-center gap-1.5 rounded-4 px-1 py-1 text-left text-sm font-medium text-ink-gray-7 hover:bg-surface-gray-2"
              :aria-expanded="expanded(section.kind, section.rows, activeInternal)"
              @click="toggleSection(section.kind)"
            >
              <span
                :class="expanded(section.kind, section.rows, activeInternal) ? 'lucide-chevron-down' : 'lucide-chevron-right'"
                class="size-3.5 shrink-0"
                aria-hidden="true"
              />
              <span :class="section.icon" class="size-4 shrink-0" aria-hidden="true" />
              <span class="min-w-0 flex-1 truncate">{{ __(section.label) }}</span>
              <span
                v-if="section.unread"
                class="rounded-full bg-surface-green-2 px-1.5 text-xs text-ink-green-3 tabular-nums"
                :title="section.exactUnread ? __('Unread conversations') : __('Unread conversations loaded')"
                >{{ section.unread }}</span
              >
            </button>
            <Button
              size="sm"
              variant="ghost"
              icon="lucide-plus"
              :label="__('New conversation') + ' — ' + __(section.label)"
              @click="newConversation(section.createKind)"
            />
          </div>
          <template v-if="expanded(section.kind, section.rows, activeInternal)">
            <nav class="flex flex-col gap-0.5" :aria-label="__(section.label)">
              <InternalConversationRow v-for="row in section.rows" :key="row.name" :row="row" :active="row.name === activeInternal" />
            </nav>
            <ListSkeleton v-if="!section.rows.length && section.loading" :rows="2" class="px-1.5" />
            <p v-else-if="section.error" class="px-4 py-2 text-xs text-ink-red-7">
              {{ section.error }} <button class="underline" @click="loadInternal(inbox, false, section.kind)">{{ __('Retry') }}</button>
            </p>
            <p v-else-if="!section.rows.length" class="px-4 py-2 text-xs text-ink-gray-5">{{ __('No matching conversations') }}</p>
            <Button
              v-if="section.next"
              class="w-full"
              variant="ghost"
              size="sm"
              :label="__('Load more') + ' ' + __(section.label).toLowerCase()"
              :loading="section.loading"
              @click="loadInternal(inbox, true, section.kind)"
            />
          </template>
        </section>
      </template>
    </ScrollArea>

    <div v-if="selecting" class="flex shrink-0 items-center gap-1 border-t border-outline-gray-2 bg-surface-base px-2 py-1.5">
      <p class="min-w-0 flex-1 truncate pl-1 text-sm text-ink-gray-7">{{ __('{0} selected').format(picked.size) }}</p>
      <Dropdown :options="assignOptions" side="top" align="end" :disabled="!picked.size || busy">
        <Button variant="ghost" icon="lucide-user-check" :label="__('Assign')" :tooltip="__('Assign')" :disabled="!picked.size || busy" />
      </Dropdown>
      <Dropdown :options="labelOptions" side="top" align="end" :disabled="!picked.size || busy || !labelOptions.length">
        <Button
          variant="ghost"
          icon="lucide-tag"
          :label="__('Label')"
          :tooltip="__('Label')"
          :disabled="!picked.size || busy || !labelOptions.length"
        />
      </Dropdown>
      <Dropdown :options="statusOptions" side="top" align="end" :disabled="!picked.size || busy">
        <Button variant="ghost" icon="lucide-circle-check" :label="__('Status')" :tooltip="__('Status')" :disabled="!picked.size || busy" />
      </Dropdown>
      <Button
        variant="ghost"
        icon="lucide-mail-open"
        :label="__('Mark read')"
        :tooltip="__('Mark read')"
        :disabled="!picked.size || busy"
        @click="apply('read')"
      />
      <Button
        variant="ghost"
        size="sm"
        :label="allPicked ? __('Clear') : __('All')"
        :tooltip="allPicked ? __('Clear selection') : __('Select all')"
        @click="pickAll"
      />
      <Button variant="ghost" icon="lucide-x" :label="__('Cancel')" :tooltip="__('Stop selecting')" @click="toggleSelecting" />
    </div>
    <ResolveDialog
      v-model:open="resolving"
      :rules="rules"
      :waiting="rules.when_waiting !== 'Allow'"
      :count="picked.size"
      :busy="busy"
      @confirm="(extra) => apply('status', 'Resolved', extra)"
    />
  </div>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { Avatar, Badge, Button, Dropdown, FormControl, ScrollArea, Spinner, call, debounce, toast } from 'frappe-ui'
import ConversationRow from './ConversationRow.vue'
import InternalConversationRow from './InternalConversationRow.vue'
import { useRoute, useRouter } from 'vue-router'
import {
  internalInbox,
  checkInternal,
  loadInternal,
  internalAllowed,
  externalAllowed,
  compatibleScope,
  setConversationType,
  refreshInternalCounts,
  requestInternalConversation,
} from '@/data/internalInbox'
import { useSocket } from '@/data/socket'
import { INTERNAL_SECTIONS, loadedUnread, sectionExpanded } from '@/utils/conversationSections'
import EmptyState from '@/components/Common/EmptyState.vue'
import ListSkeleton from '@/components/Common/ListSkeleton.vue'
import ResolveDialog from './ResolveDialog.vue'
import {
  STATUSES,
  agents,
  bulkUpdate,
  counts,
  inbox,
  labelMeta,
  labels,
  loadConversations,
  loadMoreConversations,
  loadResolveRules,
  setFilters,
  setActivity,
  setChannel,
} from '@/data/inbox'
import { session } from '@/data/session'
import { errorMessage, shortTime, countLabel } from '@/utils/format'
import { linkMeta } from '@/data/integrations'
import { translate as __ } from '@/translation'

const props = defineProps({
  active: { type: String, default: null },
  activeInternal: { type: String, default: null },
  activeIssue: { type: String, default: null },
  issueRevision: { type: Number, default: 0 },
  compact: { type: Boolean, default: false },
})

const activityFilters = [
  { value: 'all', label: 'All' },
  { value: 'chats', label: 'Chats' },
  { value: 'calls', label: 'Calls' },
  { value: 'active', label: 'Active calls' },
  { value: 'missed', label: 'Missed calls' },
]
const query = ref(inbox.search)
const route = useRoute(),
  router = useRouter()
const types = [
  { value: 'all', label: 'All' },
  { value: 'internal', label: 'Internal' },
  { value: 'external', label: 'External' },
]
const showInternal = computed(() => internalAllowed(inbox) && !selecting.value)
const showExternal = computed(() => externalAllowed(inbox))
const contactSectionLabel = computed(() =>
  session.user.issue_inbox_enabled && inbox.channel !== 'Instagram'
    ? __('Contact conversations (not issue-linked)')
    : __('Contact conversations'),
)
const externalRows = computed(() => (showExternal.value ? inbox.rows : []))
const showIssues = computed(
  () =>
    showExternal.value &&
    !selecting.value &&
    !inbox.link &&
    (!inbox.channel || inbox.channel === 'WhatsApp') &&
    ['all', 'chats'].includes(inbox.activity) &&
    ['all', 'mine', 'unread', 'overdue', 'followups', 'snoozed'].includes(inbox.view) &&
    session.user.name !== 'Guest',
)
const issueRows = ref([]),
  issuesLoading = ref(false),
  issuesMore = ref(false),
  issuesError = ref(false)
const archiveMode = ref(route.query.archive === '1'),
  issuePicking = ref(false),
  issuePicked = ref([])
function toggleIssue(name) {
  issuePicked.value = issuePicked.value.includes(name) ? issuePicked.value.filter((n) => n !== name) : [...issuePicked.value, name]
}
async function bulkArchive() {
  if (!issuePicked.value.length || issuesLoading.value) return
  try {
    await call('onechat.inbox.issue_retention.set_archive', { names: issuePicked.value, archived: archiveMode.value ? 0 : 1 })
    issuePicking.value = false
    issuePicked.value = []
    toast.success(archiveMode.value ? __('Conversations restored') : __('Conversations archived'))
    await loadIssues()
    counts.fetch()
  } catch {
    toast.error(__('Could not change conversation archive status'))
  }
}
let issueGeneration = 0
async function loadIssues(append = false) {
  if (append && issuesLoading.value) return
  const generation = ++issueGeneration
  if (!showIssues.value) {
    issueRows.value = []
    issuesMore.value = false
    issuesLoading.value = false
    return
  }
  issuesLoading.value = true
  issuesError.value = false
  try {
    const result = await call('onechat.inbox.issue_workspace.list_issues', {
      status: archiveMode.value ? 'Archived' : inbox.status ? inbox.status[0].toUpperCase() + inbox.status.slice(1) : 'All',
      view: archiveMode.value ? (inbox.view === 'mine' ? 'mine' : 'all') : inbox.view,
      label: inbox.label || null,
      search: inbox.search || '',
      start: append ? issueRows.value.length : 0,
      limit: archiveMode.value ? 25 : 30,
    })
    if (generation !== issueGeneration || !alive) return
    const fresh = result.rows || []
    issueRows.value = append ? [...new Map([...issueRows.value, ...fresh].map((row) => [row.name, row])).values()] : fresh
    issuesMore.value = fresh.length === (archiveMode.value ? 25 : 30)
  } catch {
    if (generation === issueGeneration && alive) {
      issueRows.value = []
      issuesMore.value = false
      issuesError.value = true
    }
  } finally {
    if (generation === issueGeneration && alive) issuesLoading.value = false
  }
}
function refreshIssues() {
  if (document.visibilityState === 'visible') void loadIssues()
}
function invalidateIssues() {
  issueRows.value = []
  void loadIssues()
}

const visibleSections = computed(() =>
  showInternal.value
    ? INTERNAL_SECTIONS.map((section) => {
        const state = internalInbox.sections[section.kind],
          totals = internalInbox.counts.by_kind?.[section.kind]
        const exactUnread = !!totals && !inbox.search && inbox.activity === 'all' && ['all', 'unread'].includes(inbox.view)
        return { ...section, ...state, exactUnread, unread: exactUnread ? totals.unread : loadedUnread(state.rows) }
      })
    : [],
)
const collapsed = ref({})
function expanded(kind, rows, active) {
  return sectionExpanded(collapsed.value, kind, active, rows, inbox.search)
}
function toggleSection(kind) {
  collapsed.value = { ...collapsed.value, [kind]: !collapsed.value[kind] }
}
function setSentinel(el) {
  sentinel.value = el
}
async function chooseType(value) {
  if (selecting.value) toggleSelecting()
  if (value === 'internal' && !compatibleScope(inbox)) {
    if (inbox.channel) setChannel(null)
    await router.push({ name: 'Inbox' })
  }
  setConversationType(value)
}
function newConversation(kind = 'DM') {
  requestInternalConversation(typeof kind === 'string' ? kind : 'DM')
  if (route.name !== 'InternalConversations') router.push({ name: 'InternalConversations', query: route.query })
}
const selecting = ref(false)
const busy = ref(false)
const picked = ref(new Set())

const allPicked = computed(() => inbox.rows.length > 0 && inbox.rows.every((row) => picked.value.has(row.name)))

function toggleSelecting() {
  selecting.value = !selecting.value
  picked.value = new Set()
}

function pick(name) {
  const next = new Set(picked.value)
  if (next.has(name)) next.delete(name)
  else next.add(name)
  picked.value = next
}

function pickAll() {
  picked.value = allPicked.value ? new Set() : new Set(inbox.rows.map((row) => row.name))
}

const rules = ref({ require_reason: false, reasons: [], when_waiting: 'Allow', only_owner: false, is_admin: false })
const resolving = ref(false)

async function resolvePicked() {
  try {
    rules.value = await loadResolveRules()
  } catch {
    rules.value = { ...rules.value }
  }
  if (rules.value.require_reason || rules.value.require_note || rules.value.when_waiting !== 'Allow') {
    resolving.value = true
    return
  }
  apply('status', 'Resolved')
}

async function apply(action, value = null, extra = {}) {
  const contacts = [...picked.value]
  if (!contacts.length) return
  busy.value = true
  try {
    const done = await bulkUpdate(contacts, action, value, extra)
    resolving.value = false
    if (done < contacts.length) {
      toast.warning(__('{0} of {1} conversations updated. The rest are blocked by your resolve rules.').format(done, contacts.length))
    } else {
      toast.success(__('{0} conversations updated').format(done))
    }
    selecting.value = false
    picked.value = new Set()
  } catch (error) {
    toast.error(errorMessage(error))
  } finally {
    busy.value = false
  }
}

const assignOptions = computed(() => [
  { label: __('Assign to me'), icon: 'lucide-user', onClick: () => apply('assign', session.user.name) },
  { label: __('Unassign'), icon: 'lucide-user-x', onClick: () => apply('assign', '') },
  {
    group: __('Teammates'),
    options: (agents.data || [])
      .filter((row) => row.name !== session.user.name)
      .map((row) => ({ label: row.full_name || row.name, onClick: () => apply('assign', row.name) })),
  },
])

const channels = computed(() => counts.data?.channels || [])

const labelOptions = computed(() => {
  const rows = labels.data || []
  if (!rows.length) return []
  return [
    {
      group: __('Add label'),
      options: rows.map((row) => ({ label: row.label_name || row.name, onClick: () => apply('add_label', row.name) })),
    },
    {
      group: __('Remove label'),
      options: rows.map((row) => ({ label: row.label_name || row.name, onClick: () => apply('remove_label', row.name) })),
    },
  ]
})

const statusOptions = computed(() =>
  Object.values(STATUSES).map((status) => ({
    label: __(status),
    onClick: () => (status === 'Resolved' ? resolvePicked() : apply('status', status)),
  })),
)
const scrollArea = ref(null)
const sentinel = ref(null)

const search = debounce(
  (value) => setFilters({ view: inbox.view, link: inbox.link, status: inbox.status, label: inbox.label, search: value.trim() }),
  300,
)

watch(query, (value) => search(value || ''))

const EMPTY = {
  all: {
    icon: 'lucide-message-circle',
    title: 'No conversations yet',
    description: 'When a contact messages your WhatsApp number, the chat shows up here.',
  },
  unread: {
    icon: 'lucide-mail-check',
    title: 'No unread conversations',
    description: 'You are all caught up.',
  },
  mine: {
    icon: 'lucide-user-check',
    title: 'Nothing assigned to you',
    description: 'Conversations assigned to you will appear here.',
  },
  mentions: {
    icon: 'lucide-at-sign',
    title: 'No mentions',
    description: 'When a teammate mentions you in an internal note, the conversation shows up here for 30 days.',
  },
  overdue: {
    icon: 'lucide-timer',
    title: 'Nothing overdue',
    description: 'Chats waiting longer than your reply time show up here.',
  },
  followups: {
    icon: 'lucide-bell-ring',
    title: 'No follow-ups',
    description: 'Set a reminder from a chat and it waits here until it is due.',
  },
  snoozed: {
    icon: 'lucide-alarm-clock',
    title: 'Nothing snoozed',
    description: 'Snoozed chats wait here and come back at the time you pick, or when the customer replies.',
  },
}

const EMPTY_STATUS = {
  open: {
    icon: 'lucide-circle-dot',
    title: 'No open conversations',
    description: 'New and reopened conversations show up here.',
  },
  pending: {
    icon: 'lucide-clock',
    title: 'No pending conversations',
    description: 'Conversations you mark as pending wait here.',
  },
  resolved: {
    icon: 'lucide-circle-check',
    title: 'No resolved conversations',
    description: 'Conversations you resolve are kept here.',
  },
}

const empty = computed(() => {
  if (inbox.search) {
    return {
      icon: 'lucide-search-x',
      title: __('No matches'),
      description: __('No conversation matches "{0}".').format(inbox.search),
    }
  }

  if (inbox.activity !== 'all')
    return { icon: 'lucide-filter', title: __('No matching conversations'), description: __('Try another activity filter or view.') }
  if (internalInbox.type === 'internal' && compatibleScope(inbox))
    return {
      icon: 'lucide-users',
      title: __('No matching internal conversations'),
      description: __('Start a new conversation or change your filters.'),
    }
  const base = EMPTY_STATUS[inbox.status] || EMPTY[inbox.view] || EMPTY.all
  if (inbox.label) {
    return {
      icon: 'lucide-tag',
      title: __('No conversations labelled {0}').format(labelMeta(inbox.label).label_name),
      description: __('Add this label to a conversation from its header.'),
    }
  }

  const link = inbox.link ? linkMeta(inbox.link) : null
  const title = link ? __('No conversations with {0}').format(link.label.toLowerCase()) : __(base.title)

  return { icon: link?.icon || base.icon, title, description: __(base.description) }
})

let observer = null

watch(
  [sentinel, () => inbox.rows.length],
  ([element]) => {
    observer?.disconnect()
    if (!element) return

    observer = new IntersectionObserver(
      (entries) => {
        if (showExternal.value && !showInternal.value && entries.some((entry) => entry.isIntersecting)) loadMoreConversations()
      },
      { root: scrollArea.value?.viewportElement || null, rootMargin: '200px' },
    )
    observer.observe(element)
  },
  { flush: 'post' },
)

let socket,
  timer,
  issueTimer,
  alive = true
function refreshInternal() {
  if (document.visibilityState === 'visible') {
    loadInternal(inbox)
    refreshInternalCounts()
  }
}
watch(
  () => [inbox.view, inbox.status, inbox.link, inbox.label, inbox.channel, inbox.activity, inbox.search, internalInbox.type],
  () => {
    if (!compatibleScope(inbox) && internalInbox.type === 'internal') setConversationType('all')
    loadInternal(inbox)
  },
)
watch(showIssues, (value) => {
  if (!value) archiveMode.value = false
})
watch(
  () => [showIssues.value, inbox.view, inbox.status, inbox.search, inbox.label, props.issueRevision, archiveMode.value],
  () => {
    issueRows.value = []
    issuePicked.value = []
    issuePicking.value = false
    void loadIssues()
  },
)
onMounted(async () => {
  socket = useSocket()
  socket.on('onechat_issue_message', refreshIssues)
  socket.on('onechat_issue_read', refreshIssues)
  socket.on('onechat_access_changed', invalidateIssues)
  void loadIssues()
  issueTimer = setInterval(refreshIssues, 15000)
  if (!agents.data) agents.fetch()
  if ((await checkInternal()) && alive) {
    refreshInternal()
    socket.on('onechat_internal_activity', refreshInternal)
    timer = setInterval(refreshInternal, 15000)
  }
})
onBeforeUnmount(() => {
  alive = false
  issueGeneration++
  observer?.disconnect()
  clearInterval(timer)
  clearInterval(issueTimer)
  socket?.off('onechat_internal_activity', refreshInternal)
  socket?.off('onechat_issue_message', refreshIssues)
  socket?.off('onechat_issue_read', refreshIssues)
  socket?.off('onechat_access_changed', invalidateIssues)
})
</script>
