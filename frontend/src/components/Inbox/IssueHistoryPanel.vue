<template>
  <section class="space-y-3" :aria-label="__('Conversation history')">
    <div class="flex items-center justify-between">
      <h3 class="font-semibold">{{ __('Previous conversations') }}</h3>
      <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh history')" :loading="loading || summaryLoading" @click="load(true)" />
    </div>
    <Skeleton v-if="summaryLoading" class="h-24 w-full rounded-lg" />
    <div v-else-if="summary" class="space-y-3 rounded-lg border border-outline-gray-1 p-3">
      <div class="flex items-end justify-between gap-2">
        <div>
          <p class="text-2xl font-semibold tabular-nums text-ink-gray-9">{{ summary.total }}</p>
          <p class="text-xs text-ink-gray-5">{{ __('Visible previous conversations') }}</p>
        </div>
        <div v-if="summary.total" class="text-right">
          <p class="text-lg font-semibold tabular-nums text-ink-gray-9">{{ completedCount(summary,['resolved']) }}</p>
          <p class="text-xs text-ink-gray-5">{{ __('Resolved') }}</p>
        </div>
      </div>
      <IssueStatusBreakdown :summary="summary" />
    </div>
    <ErrorMessage :message="summaryError || error" />
    <Skeleton v-if="loading && !rows.length" class="h-12 w-full" />
    <p v-else-if="!rows.length && !error" class="text-xs text-ink-gray-5">{{ __('No other conversations you can access.') }}</p>
    <div v-if="rows.length" class="relative space-y-2">
      <div class="absolute bottom-4 left-[7px] top-4 w-px bg-outline-gray-2" aria-hidden="true" />
      <div v-for="item in rows" :key="item.name" class="relative flex items-start gap-2">
        <span class="relative mt-3 flex size-4 shrink-0 items-center justify-center rounded-full bg-surface-base" aria-hidden="true">
          <span class="size-2 rounded-full" :style="{backgroundColor:statusMeta(item.status).color}" />
        </span>
        <button type="button" class="flex min-w-0 flex-1 flex-col gap-1 rounded-lg border border-outline-gray-1 px-2.5 py-2 text-left hover:bg-surface-gray-1 focus-visible:focus-ring" @click="$emit('select',item.name)">
          <div class="flex w-full items-start gap-2"><p class="min-w-0 flex-1 break-words text-xs font-medium text-ink-gray-9">{{ item.subject || item.name }}</p><span class="lucide-chevron-right mt-0.5 size-3.5 shrink-0 text-ink-gray-5" aria-hidden="true" /></div>
          <div class="flex flex-wrap items-center gap-1.5"><Badge :theme="statusMeta(item.status).theme" :label="__(item.status)" size="sm" /><Badge v-if="item.linked" :label="__('Related')" variant="outline" size="sm" /></div>
          <p class="text-[11px] text-ink-gray-5">{{ item.opened_at ? formatDateTime(item.opened_at) : item.name }}</p>
        </button>
      </div>
    </div>
    <Button v-if="hasMore" class="w-full" variant="subtle" :label="__('More conversations')" :loading="loading" :disabled="summaryLoading" @click="load(false)" />
  </section>
</template>
<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { Badge, Button, ErrorMessage, Skeleton, call } from 'frappe-ui'
import IssueStatusBreakdown from './IssueStatusBreakdown.vue'
import { completedCount, statusMeta } from '@/utils/issueInsight'
import { formatDateTime } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({issue:{type:String,required:true},revision:Number})
defineEmits(['select'])
const rows = ref([]), hasMore = ref(false), loading = ref(false), error = ref('')
const summary = ref(null), summaryLoading = ref(false), summaryError = ref('')
let generation = 0, start = 0
async function loadSummary(id) {
  summaryLoading.value = true; summaryError.value = ''
  try {
    const data = await call('onechat.inbox.issue_workspace.conversation_insights',{name:props.issue})
    if (id === generation) summary.value = data || null
  } catch { if (id === generation) { summary.value = null; summaryError.value = __('Could not load conversation summary.') } }
  finally { if (id === generation) summaryLoading.value = false }
}
async function load(reset) {
  if (!reset && loading.value) return
  const id = ++generation
  if (reset) { rows.value = []; hasMore.value = false; start = 0; summary.value = null; void loadSummary(id) }
  else summaryLoading.value = false
  loading.value = true; error.value = ''
  try {
    const data = await call('onechat.inbox.issue_workspace.conversation_history',{name:props.issue,start})
    if (id !== generation) return
    rows.value = [...new Map([...rows.value,...(data.rows || [])].map(row=>[row.name,row])).values()]
    hasMore.value = !!data.has_more
    start = data.next_start || 0
  } catch {
    if (id === generation) { rows.value = []; hasMore.value = false; summary.value = null; summaryLoading.value = false; ++generation; loading.value = false; error.value = __('Could not verify conversation history access.') }
  } finally { if (id === generation) loading.value = false }
}
watch(()=>[props.issue,props.revision],()=>load(true),{immediate:true})
onBeforeUnmount(()=>{++generation})
</script>
