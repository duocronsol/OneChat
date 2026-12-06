<template>
  <RouterLink :to="{name:'InternalConversations',params:{thread:row.name},query:route.query}" class="flex w-full items-center gap-3 rounded-4 px-2.5 py-2.5 text-left focus-visible:focus-ring" :class="active?'bg-surface-gray-3':'hover:bg-surface-gray-2'">
    <Avatar v-if="row.kind==='DM'" :label="row.title" size="xl"/>
    <span v-else class="flex size-10 shrink-0 items-center justify-center rounded-full bg-surface-gray-2 text-ink-gray-7"><span :class="row.kind==='Channel'?'lucide-hash':'lucide-users'" class="size-5" /></span>
    <div class="min-w-0 flex-1">
      <div class="flex items-baseline gap-1.5">
        <span class="min-w-0 flex-1 truncate text-base" :class="row.unread?'font-semibold':'font-medium'">{{ row.title }}</span>
        <span :class="row.kind==='DM'?'lucide-user-round':row.kind==='Channel'?'lucide-hash':'lucide-users'" class="size-3.5 shrink-0 text-ink-gray-5" :title="__('Internal conversation')" />
        <span v-if="row.follow_up" class="lucide-flag size-3 shrink-0 text-ink-gray-6" :title="__('Personal follow-up')" />
        <span v-if="row.pinned" class="lucide-pin size-3 shrink-0 text-ink-gray-5" :title="__('Pinned')" />
        <span v-if="row.muted" class="lucide-bell-off size-3 shrink-0 text-ink-gray-5" :title="__('Muted')" />
        <span class="shrink-0 text-xs text-ink-gray-5">{{ shortTime(row.last_activity) }}</span>
      </div>
      <div class="mt-1 flex items-center gap-2">
        <p class="min-w-0 flex-1 truncate text-sm text-ink-gray-5">{{ row.preview||__('No messages yet') }}</p>
        <Badge v-if="row.unread" variant="solid" theme="green" size="sm">{{ countLabel(row.unread) }}</Badge>
      </div>
    </div>
  </RouterLink>
</template>
<script setup>
import { Avatar,Badge } from 'frappe-ui'
import {useRoute} from 'vue-router'
import {shortTime,countLabel} from '@/utils/format'
import {translate as __} from '@/translation'
defineProps({row:Object,active:Boolean})
const route=useRoute()
</script>
