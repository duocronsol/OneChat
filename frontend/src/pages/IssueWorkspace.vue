<template>
  <div class="flex h-full min-h-0 bg-surface-base">
    <IssueConversationList
      v-if="!compact || !selected"
      :rows="rows"
      :selected="selected"
      :loading="loading"
      :has-more="hasMore"
      class="min-w-0"
      :class="compact ? 'flex-1' : 'w-80 shrink-0 border-r'"
      @select="select"
      @filter="filter"
      @more="loadList(true)"
    />
    <section v-if="selected" class="flex min-w-0 flex-1 flex-col">
      <ConversationHeaderFrame :compact="compact">
        <template #navigation
          ><Button v-if="compact" variant="ghost" icon="lucide-arrow-left" :tooltip="__('Back')" @click="select(null)"
        /></template>
        <template #avatar><Avatar :label="detail?.contact_name || __('Conversation')" size="xl" /></template>
        <template #identity>
          <p class="truncate text-sm font-semibold">{{ detail?.subject || __('Conversation') }}</p>
          <p class="truncate text-xs text-ink-gray-5">
            {{ detail?.contact_name }}<span v-if="detail"> · {{ detail.name }}</span>
          </p>
        </template>
        <template #actions>
          <Badge v-if="detail" :label="detail.status" />
          <Button variant="ghost" icon="lucide-refresh-cw" :tooltip="__('Refresh')" @click="refresh" />
        </template>
      </ConversationHeaderFrame>
      <div v-if="error" class="p-4 text-sm text-ink-red-6" role="alert">{{ error }}</div>
      <div v-else-if="threadLoading" class="p-5 text-sm text-ink-gray-5" role="status">{{ __('Loading conversation…') }}</div>
      <div v-else class="min-h-0 flex-1 overflow-y-auto p-4">
        <div class="mx-auto flex max-w-3xl flex-col gap-3">
          <Button
            v-if="moreMessages"
            class="self-center"
            variant="subtle"
            :loading="olderLoading"
            :label="__('Earlier messages')"
            @click="loadOlder"
          />
          <p v-if="!messages.length" class="py-8 text-center text-sm text-ink-gray-5">{{ __('No messages in this conversation') }}</p>
          <div
            v-for="item in messages"
            :key="item.name"
            class="max-w-[85%] rounded-xl px-3 py-2 text-sm"
            :class="item.type === 'Outgoing' ? 'self-end bg-surface-green-1' : 'self-start bg-surface-gray-2'"
          >
            <p class="whitespace-pre-wrap break-words">{{ item.message || __(item.content_type || 'Message') }}</p>
            <p class="mt-1 text-right text-xs text-ink-gray-5">{{ clock(item.creation) }}</p>
          </div>
        </div>
      </div>
      <div class="border-t px-4 py-3 text-center text-xs text-ink-gray-5">{{ __('Conversation history · read-only preview') }}</div>
    </section>
    <div v-else-if="!compact" class="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
      <EmptyStateIllustration name="conversation" :size="140" />
      <p class="text-base font-medium">{{ __('Pick a conversation') }}</p>
      <p class="max-w-xs text-sm text-ink-gray-5">{{ __('Each issue has its own history and assigned agent.') }}</p>
      <p v-if="error" class="text-sm text-ink-red-6" role="alert">{{ error }}</p>
    </div>
  </div>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Badge, Button, call } from 'frappe-ui'
import IssueConversationList from '@/components/Inbox/IssueConversationList.vue'
import ConversationHeaderFrame from '@/components/Inbox/ConversationHeaderFrame.vue'
import EmptyStateIllustration from '@/components/Common/EmptyStateIllustration.vue'
import { clock } from '@/utils/format'
import { useSocket } from '@/data/socket'
import { translate as __ } from '@/translation'
defineProps({ compact: Boolean })
const route = useRoute(),
  router = useRouter(),
  socket = useSocket()
const rows = ref([]),
  selected = ref(null),
  detail = ref(null),
  messages = ref([])
const loading = ref(false),
  threadLoading = ref(false),
  olderLoading = ref(false),
  hasMore = ref(false),
  moreMessages = ref(false),
  error = ref(''),
  status = ref('Open')
const api = 'onechat.inbox.issue_workspace.'
let listGeneration = 0,
  threadGeneration = 0,
  disposed = false
async function loadList(append = false) {
  if (disposed || (append && loading.value)) return
  const generation = ++listGeneration
  loading.value = true
  try {
    const result = await call(api + 'list_issues', { status: status.value, start: append ? rows.value.length : 0, limit: 30 })
    if (disposed || generation !== listGeneration) return
    const fresh = result.rows || []
    rows.value = append ? [...new Map([...rows.value, ...fresh].map((row) => [row.name, row])).values()] : fresh
    hasMore.value = fresh.length === 30
  } catch {
    if (generation === listGeneration && !disposed) {
      rows.value = []
      hasMore.value = false
      error.value = __('Unable to load conversations.')
    }
  } finally {
    if (generation === listGeneration && !disposed) loading.value = false
  }
}
async function loadThread(name) {
  const generation = ++threadGeneration
  detail.value = null
  messages.value = []
  moreMessages.value = false
  olderLoading.value = false
  error.value = ''
  if (!name) {
    threadLoading.value = false
    return
  }
  threadLoading.value = true
  try {
    const result = await call(api + 'thread', { name, limit: 40 })
    if (disposed || generation !== threadGeneration || name !== selected.value) return
    detail.value = result.conversation
    messages.value = [...(result.messages || [])].reverse()
    moreMessages.value = messages.value.length === 40
  } catch {
    if (generation === threadGeneration && !disposed) {
      error.value = __('This conversation is unavailable or no longer assigned to you.')
      detail.value = null
      messages.value = []
    }
  } finally {
    if (generation === threadGeneration && !disposed) threadLoading.value = false
  }
}
async function loadOlder() {
  if (olderLoading.value || !messages.value.length || !moreMessages.value) return
  const generation = threadGeneration,
    name = selected.value
  olderLoading.value = true
  try {
    const result = await call(api + 'thread', { name, limit: 40, before: messages.value[0].creation })
    if (disposed || generation !== threadGeneration || name !== selected.value) return
    const older = [...(result.messages || [])].reverse()
    messages.value = [...new Map([...older, ...messages.value].map((row) => [row.name, row])).values()]
    moreMessages.value = older.length === 40
  } catch {
    if (generation === threadGeneration && !disposed) {
      detail.value = null
      messages.value = []
      moreMessages.value = false
      error.value = __('Conversation access could not be verified.')
    }
  } finally {
    if (generation === threadGeneration && !disposed) olderLoading.value = false
  }
}
function select(name) {
  router.replace({ name: 'IssueWorkspace', params: { issue: name || '' } })
}
function filter(value) {
  status.value = value
  rows.value = []
  select(null)
  void loadList()
}
function refresh() {
  // Revoke rendered history immediately; late responses from an earlier
  // selection or assignment must not repopulate it.
  rows.value = []
  void loadList()
  void loadThread(selected.value)
}
watch(
  () => route.params.issue,
  (name) => {
    selected.value = name || null
    void loadThread(selected.value)
  },
  { immediate: true },
)
onMounted(() => {
  void loadList()
  socket.on('onechat_access_changed', refresh)
  socket.on('connect', refresh)
})
onBeforeUnmount(() => {
  disposed = true
  listGeneration++
  threadGeneration++
  socket.off('onechat_access_changed', refresh)
  socket.off('connect', refresh)
  rows.value = []
  messages.value = []
  detail.value = null
})
</script>
