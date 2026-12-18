<template>
  <section class="space-y-2" :aria-label="__('Conversation history')">
    <div class="flex items-center justify-between">
      <h3 class="font-medium">{{ __('Previous conversations') }}</h3>
      <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh history')" :loading="loading" @click="load(true)" />
    </div>
    <ErrorMessage :message="error" />
    <Skeleton v-if="loading && !rows.length" class="h-12 w-full" />
    <p v-else-if="!rows.length && !error" class="text-xs text-ink-gray-5">{{ __('No other conversations you can access.') }}</p>
    <button v-for="item in rows" :key="item.name" type="button" class="w-full space-y-1 rounded-md border p-2 text-left hover:bg-surface-gray-2 focus-visible:focus-ring" @click="$emit('select',item.name)">
      <p class="break-words font-medium">{{ item.subject || item.name }}</p>
      <div class="flex flex-wrap items-center gap-1"><Badge :label="__(item.status)" /><Badge v-if="item.linked" :label="__('Related')" variant="outline" /></div>
      <p class="text-xs text-ink-gray-5">{{ item.opened_at ? formatDateTime(item.opened_at) : item.name }}</p>
    </button>
    <Button v-if="hasMore" class="w-full" variant="subtle" :label="__('More conversations')" :loading="loading" @click="load(false)" />
  </section>
</template>
<script setup>
import { onBeforeUnmount, ref, watch } from 'vue'
import { Badge, Button, ErrorMessage, Skeleton, call } from 'frappe-ui'
import { formatDateTime } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({issue:{type:String,required:true},revision:Number})
defineEmits(['select'])
const rows = ref([]), hasMore = ref(false), loading = ref(false), error = ref('')
let generation = 0, start = 0
async function load(reset) {
  if (!reset && loading.value) return
  const id = ++generation
  if (reset) { rows.value = []; hasMore.value = false; start = 0 }
  loading.value = true; error.value = ''
  try {
    const data = await call('onechat.inbox.issue_workspace.conversation_history',{name:props.issue,start})
    if (id !== generation) return
    rows.value = [...new Map([...rows.value,...(data.rows || [])].map(row=>[row.name,row])).values()]
    hasMore.value = !!data.has_more
    start = data.next_start || 0
  } catch {
    if (id === generation) { rows.value = []; hasMore.value = false; error.value = __('Could not verify conversation history access.') }
  } finally { if (id === generation) loading.value = false }
}
watch(()=>[props.issue,props.revision],()=>load(true),{immediate:true})
onBeforeUnmount(()=>{++generation})
</script>
