<template>
  <div v-if="segments.length" class="space-y-2">
    <div class="flex h-2.5 w-full overflow-hidden rounded-full bg-surface-gray-2" aria-hidden="true">
      <span v-for="segment in segments" :key="segment.status" class="h-full first:rounded-l-full last:rounded-r-full" :style="{width:segment.percent+'%',backgroundColor:segment.color}" :title="__(segment.status)+' · '+segment.count" />
    </div>
    <div class="grid grid-cols-2 gap-x-3 gap-y-1.5">
      <div v-for="segment in segments" :key="segment.status" class="flex min-w-0 items-start gap-1.5 text-xs">
        <span class="mt-1 size-2 shrink-0 rounded-full" :style="{backgroundColor:segment.color}" aria-hidden="true" />
        <span class="min-w-0 flex-1 break-words text-ink-gray-6">{{ __(segment.status) }}</span>
        <span class="shrink-0 font-medium tabular-nums text-ink-gray-9">{{ segment.count }}</span>
      </div>
    </div>
  </div>
</template>
<script setup>
import { computed } from 'vue'
import { breakdown } from '@/utils/issueInsight'
import { translate as __ } from '@/translation'
const props = defineProps({summary:{type:Object,default:null}})
const segments = computed(()=>breakdown(props.summary))
</script>
