<template>
  <section class="flex h-full min-h-0 flex-col bg-surface-base">
    <div class="space-y-2 border-b px-3 py-3">
      <div class="flex items-center gap-2">
        <h2 class="flex-1 text-lg font-semibold text-ink-gray-9">{{ __('Conversations') }}</h2>
        <Button v-if="allowNew" variant="ghost" icon="lucide-plus" :tooltip="__('New conversation')" @click="emit('new')" />
      </div>
      <FormControl
        v-if="!review"
        v-model="query"
        type="search"
        :placeholder="status === 'Archived' ? __('Search archived issues and messages') : __('Find a customer or issue')"
      />
      <div v-if="!review" class="flex flex-wrap items-center gap-1" role="group" :aria-label="__('Conversation status')">
        <Button
          v-for="item in tabs"
          :key="item.value"
          size="sm"
          :variant="status === item.value ? 'solid' : 'ghost'"
          :label="__(item.label)"
          @click="setStatus(item.value)"
        />
      </div>
    </div>
    <div class="min-h-0 flex-1 overflow-y-auto p-2">
      <p v-if="loading" class="p-4 text-sm text-ink-gray-5" role="status">{{ __('Loading conversations…') }}</p>
      <p v-else-if="!visibleRows.length" class="p-4 text-sm text-ink-gray-5">{{ __('No matching conversations') }}</p>
      <button
        v-for="row in visibleRows"
        :key="row.name"
        type="button"
        :aria-current="row.name === selected ? 'true' : undefined"
        class="flex w-full items-start gap-3 rounded-4 px-2.5 py-3 text-left transition-colors focus-visible:focus-ring"
        :class="row.name === selected ? 'bg-surface-gray-3' : 'hover:bg-surface-gray-2'"
        @click="emit('select', row.name)"
      >
        <Avatar :label="row.contact_name" size="xl" class="shrink-0" />
        <div class="min-w-0 flex-1">
          <div class="flex items-center gap-2">
            <p class="min-w-0 flex-1 truncate text-sm font-medium text-ink-gray-9">{{ row.contact_name }}</p>
            <span class="shrink-0 text-xs text-ink-gray-5">{{ shortTime(row.issue_last_message_at || row.opened_at) }}</span>
          </div>
          <p class="truncate text-sm font-semibold text-ink-gray-9">{{ row.subject || __('Conversation') }}</p>
          <p class="mt-0.5 truncate text-xs text-ink-gray-6">{{ row.preview || __('No messages yet') }}</p>
          <div class="mt-1 flex items-center gap-1.5 text-xs text-ink-gray-5">
            <span class="truncate">{{ row.name }}</span>
            <span v-if="row.team" class="truncate">· {{ row.team }}</span>
            <span class="flex-1" />
            <Badge v-if="row.issue_priority === 'Urgent'" theme="red" size="sm">{{ __('Urgent') }}</Badge>
            <Badge v-if="row.issue_unread_count > 0" variant="solid" theme="green" size="sm">{{
              countLabel(row.issue_unread_count)
            }}</Badge>
          </div>
        </div>
      </button>
      <Button v-if="hasMore && !loading" class="mx-auto mt-3" variant="subtle" :label="__('Load more')" @click="emit('more')" />
    </div>
  </section>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { Avatar, Badge, Button, FormControl } from 'frappe-ui'
import { shortTime, countLabel } from '@/utils/format'
import { translate as __ } from '@/translation'
import { filterIssueRows } from '@/utils/issueList'
const props = defineProps({
  rows: { type: Array, default: () => [] },
  selected: String,
  loading: Boolean,
  allowNew: Boolean,
  hasMore: Boolean,
  review: Boolean,
})
const emit = defineEmits(['select', 'new', 'filter', 'more', 'search'])
const query = ref(''),
  status = ref('Open')
const tabs = [
  { value: 'Open', label: 'Open' },
  { value: 'Pending', label: 'Pending' },
  { value: 'Resolved', label: 'Resolved' },
  { value: 'Archived', label: 'Archived' },
]
const visibleRows = computed(() =>
  props.review || status.value === 'Archived' ? props.rows : filterIssueRows(props.rows, '', status.value),
)
watch(query, (value) => emit('search', value))
function setStatus(value) {
  status.value = value
  emit('filter', value)
}
</script>
