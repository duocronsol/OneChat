<template>
  <section v-if="enabled" class="flex flex-col gap-2" :aria-label="__('Helpdesk tickets')">
    <div class="flex items-center justify-between">
      <h3 class="flex items-center gap-1.5 text-sm font-medium text-ink-gray-7">
        <span class="lucide-headset size-4" aria-hidden="true" />
        {{ __('Helpdesk tickets') }}
      </h3>
      <Button variant="ghost" size="sm" icon="lucide-refresh-cw" :label="__('Refresh tickets')" :loading="loading" @click="load(true)" />
    </div>
    <div class="flex flex-col gap-2 rounded-4 border border-outline-gray-1 p-3">
      <ErrorMessage :message="error" />
      <Skeleton v-if="loading && !rows.length" class="h-12 w-full" />
      <p v-else-if="!rows.length && !error" class="text-sm text-ink-gray-5">
        {{ reason === 'permission' ? __('You do not have permission to read Helpdesk tickets.') : reason === 'unlinked' ? __('Link the ERPNext customer and its Helpdesk customer record to see tickets.') : __('No tickets found.') }}
      </p>
      <a
        v-for="row in rows"
        :key="row.name"
        :href="'/app/hd-ticket/' + encodeURIComponent(row.name)"
        target="_blank"
        rel="noopener"
        class="flex min-w-0 flex-col gap-1 rounded-3 px-2 py-1.5 hover:bg-surface-gray-1"
      >
        <span class="truncate text-sm font-medium text-ink-gray-9">{{ row.subject || row.name }}</span>
        <span class="truncate text-xs text-ink-gray-5">{{ row.name }} · {{ row.customer }}</span>
        <span class="flex flex-wrap items-center gap-1.5">
          <Badge variant="subtle" size="sm">{{ row.status }}</Badge>
          <Badge v-if="row.linked" variant="subtle" size="sm">{{ __('Linked to chat') }}</Badge>
          <Badge v-if="row.priority" variant="outline" size="sm">{{ row.priority }}</Badge>
        </span>
      </a>
      <Button v-if="hasMore" variant="subtle" size="sm" :label="__('Load more tickets')" :loading="loading" @click="load(false)" />
    </div>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Badge, Button, ErrorMessage, Skeleton, call } from 'frappe-ui'
import { activeIntegrations } from '@/data/integrations'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'

const props = defineProps({
  contact: { type: String, required: true },
  scopeKey: { type: String, default: '' },
})

const enabled = computed(() => activeIntegrations.value.some((row) => row.name === 'helpdesk'))
const rows = ref([])
const hasMore = ref(false)
const nextStart = ref(0)
const loading = ref(false)
const reason = ref('')
const error = ref('')
let generation = 0

async function load(reset = false) {
  if (!reset && loading.value) return
  const id = ++generation
  if (reset) {
    rows.value = []
    hasMore.value = false
    nextStart.value = 0
    reason.value = ''
  }
  error.value = ''
  if (!enabled.value || !props.contact) {
    loading.value = false
    return
  }
  loading.value = true
  try {
    const result = await call('onechat.integrations.helpdesk.tickets', {
      contact: props.contact,
      start: nextStart.value,
      include_links: 1,
    })
    if (id !== generation) return
    if (result.reason) rows.value = []
    const known = new Set(rows.value.map((row) => row.name))
    rows.value.push(...(result.rows || []).filter((row) => !known.has(row.name)))
    reason.value = result.reason || ''
    hasMore.value = !!result.has_more
    nextStart.value = result.next_start || 0
  } catch (err) {
    if (id === generation) {
      rows.value = []
      hasMore.value = false
      error.value = errorMessage(err)
    }
  } finally {
    if (id === generation) loading.value = false
  }
}

watch([enabled, () => props.contact, () => props.scopeKey], () => load(true), { immediate: true })
</script>
