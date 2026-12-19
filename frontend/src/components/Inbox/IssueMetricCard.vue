<template>
  <button type="button" class="group flex min-w-0 flex-col rounded-lg border border-outline-gray-1 bg-surface-base p-3 text-left transition-colors hover:border-outline-gray-3 hover:bg-surface-gray-1 focus-visible:focus-ring" :aria-label="label+': '+value" @click="$emit('select')">
    <div class="flex w-full items-center justify-between gap-1">
      <span :class="icon" class="size-4 text-ink-gray-6" aria-hidden="true" />
      <span class="lucide-arrow-up-right size-3.5 text-ink-gray-4 opacity-60 group-hover:opacity-100" aria-hidden="true" />
    </div>
    <span class="mt-1.5 text-2xl font-semibold leading-8 tabular-nums text-ink-gray-9">{{ value }}</span>
    <span class="break-words text-xs font-medium text-ink-gray-6">{{ label }}</span>
    <span v-if="caption" class="mt-1 break-words text-[11px] text-ink-gray-5">{{ caption }}</span>
  </button>
</template>
<script setup>
defineProps({label:{type:String,required:true},value:{type:Number,required:true},icon:{type:String,required:true},caption:String})
defineEmits(['select'])
</script>
