<template>
  <section v-if="enabled" class="flex flex-col gap-2" :aria-label="__('Order Cases')">
    <div class="flex items-center justify-between">
      <h3 class="flex items-center gap-1.5 text-sm font-medium text-ink-gray-7">
        <span class="lucide-package-check size-4" aria-hidden="true" />
        {{ __('Order Cases') }}
      </h3>
      <Button
        variant="ghost" size="sm" icon="lucide-refresh-cw" :label="__('Refresh order cases')"
        :loading="loading" @click="load(true)"
      />
    </div>
    <div class="flex flex-col gap-2 rounded-4 border border-outline-gray-1 p-3" :aria-busy="loading">
      <Skeleton v-if="loading && !rows.length" class="h-12 w-full" />
      <p v-else-if="unavailable" class="text-sm text-ink-gray-5" role="status">
        {{ __('Order case context is unavailable. Refresh to try again.') }}
      </p>
      <p v-else-if="!rows.length" class="text-sm text-ink-gray-5" role="status">
        {{ __('No order cases available for this conversation.') }}
      </p>
      <a
        v-for="row in rows" :key="row.reference"
        :href="'/helpdesk/tickets/' + encodeURIComponent(row.reference)" target="_blank" rel="noopener"
        class="flex min-w-0 items-center justify-between gap-2 rounded-3 px-2 py-1.5 hover:bg-surface-gray-1"
      >
        <span class="truncate text-sm font-medium text-ink-gray-9">{{ row.reference }}</span>
        <Badge v-if="row.stage" variant="subtle" size="sm">{{ row.stage }}</Badge>
      </a>
      <Button
        v-if="cursor" variant="subtle" size="sm" :label="__('Load more order cases')"
        :loading="loading" @click="load(false)"
      />
    </div>
  </section>
</template>

<script setup>
import { computed, ref, watch } from 'vue'
import { Badge, Button, Skeleton } from 'frappe-ui'
import { activeIntegrations } from '@/data/integrations'
import { translate as __ } from '@/translation'

const props = defineProps({
  contact: { type: String, required: true },
  scopeKey: { type: String, default: '' },
})

const enabled = computed(() => activeIntegrations.value.some((row) => row.name === 'order_desk_preview'))
const rows = ref([])
const cursor = ref(null)
const loading = ref(false)
const unavailable = ref(false)
let generation = 0

async function load(reset) {
  if (!reset && (loading.value || !cursor.value)) return
  const id = ++generation
  if (reset) {
    rows.value = []
    cursor.value = null
    unavailable.value = false
  }
  loading.value = enabled.value && !!props.contact
  if (!loading.value) return

  try {
    const query = new URLSearchParams({ contact: props.contact })
    if (cursor.value) query.set('after', cursor.value)
    const response = await fetch(`/api/method/onechat.integrations.order_desk_preview.cases?${query}`, {
      headers: { Accept: 'application/json' },
      cache: 'no-store',
    })
    if (!response.ok) throw new Error('Order context unavailable')
    const { message: result } = await response.json()
    if (id !== generation) return
    const existing = new Set(rows.value.map((row) => row.reference))
    rows.value.push(...result.rows.filter((row) => !existing.has(row.reference)))
    cursor.value = result.next_after || null
  } catch {
    if (id !== generation) return
    rows.value = []
    cursor.value = null
    unavailable.value = true
  } finally {
    if (id === generation) loading.value = false
  }
}

watch([enabled, () => props.contact, () => props.scopeKey], () => load(true), {
  immediate: true, flush: 'sync',
})
</script>
