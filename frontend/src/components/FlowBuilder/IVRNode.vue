<template>
  <div class="min-w-[184px] rounded-6 border bg-surface-base px-3 py-2.5 shadow-sm" :class="selected ? 'border-outline-gray-5' : 'border-outline-gray-2'">
    <Handle type="target" :position="Position.Top" />
    <div class="flex items-center gap-2">
      <span class="flex size-8 items-center justify-center rounded-4 bg-surface-gray-2 text-ink-gray-7">
        <span :class="definition.icon" class="size-4" aria-hidden="true" />
      </span>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-medium text-ink-gray-9">{{ __(definition.label) }}</p>
        <p class="text-xs text-ink-gray-5">{{ data.entry ? __('Entry node') : __('IVR step') }}</p>
      </div>
    </div>
    <Handle v-if="definition.outputs.length" type="source" :position="Position.Bottom" />
  </div>
</template>

<script setup>
import { computed } from 'vue'
import { Handle, Position } from '@vue-flow/core'
import { IVR_NODES } from './ivrCatalog'
import { translate as __ } from '@/translation'
const props = defineProps({ data: { type: Object, required: true }, selected: Boolean })
const definition = computed(() => IVR_NODES[props.data.kind] || IVR_NODES.hangup)
</script>
