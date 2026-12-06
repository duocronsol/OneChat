<template>
  <section v-if="enabled || rows.length" class="mt-6 flex flex-col gap-2">
    <div class="flex items-center justify-between">
      <h3 class="flex items-center gap-1.5 text-sm font-medium text-ink-gray-7"><span class="lucide-phone size-4" aria-hidden="true" />{{ __('Call history') }}</h3>
      <Button variant="ghost" size="sm" icon="lucide-refresh-cw" :label="__('Refresh calls')" :loading="loading" @click="load" />
    </div>
    <div class="flex flex-col gap-2 rounded-4 border border-outline-gray-1 p-3">
      <p v-if="!rows.length" class="text-sm text-ink-gray-5">{{ __('No calls yet') }}</p>
      <div v-for="row in rows" :key="row.name" class="flex items-center gap-2">
        <span  :class="row.direction==='Outbound'?'lucide-phone-outgoing size-4 text-ink-gray-5':'lucide-phone-incoming size-4 text-ink-gray-5'" aria-hidden="true" />
        <div class="min-w-0 flex-1">
          <p class="text-sm font-medium text-ink-gray-8">{{ row.direction==='Outbound'?__('Outgoing'):__('Incoming') }} · {{ __(row.status) }}</p>
          <p class="truncate text-xs text-ink-gray-5">{{ formatDateTime(row.creation) }}</p>
        </div>
      </div>
      <Button v-if="enabled" variant="subtle" size="sm" :label="__('Open calls')" @click="router.push({ name: 'VoiceCalls' })" />
    </div>
  </section>
</template>
<script setup>
import { ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Button, call } from 'frappe-ui'
import { formatDateTime } from '@/utils/format'
import { translate as __ } from '@/translation'
import { session } from '@/data/session'
const props = defineProps({ contact: { type: String, required: true } })
const router = useRouter()
const rows = ref([])
const enabled = ref(false)
const loading = ref(false)
let generation = 0
async function load() {
  const id = ++generation
  rows.value = []
  loading.value = true
  try {
    const data = await call('onechat.calling.inbox_activity.timeline', { contact: props.contact })
    if (id === generation) { rows.value = (data.rows || []).slice(0, 10); enabled.value = !!session.user.voice_enabled }
  } catch { if (id === generation) { rows.value = []; enabled.value = false } }
  finally { if (id === generation) loading.value = false }
}
watch(() => props.contact, load, { immediate: true })
</script>
