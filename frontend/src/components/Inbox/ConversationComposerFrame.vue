<template>
  <div class="relative min-w-0 rounded-xl border shadow-sm transition-colors focus-within:shadow-md"
    :class="privateNote?'border-outline-amber-2 bg-surface-base focus-within:border-outline-amber-4':'border-outline-gray-2 bg-surface-base focus-within:border-outline-gray-4'">
    <slot/>
    <div class="flex min-w-0 flex-wrap items-center justify-between gap-2 px-2 pb-2">
      <div class="flex min-w-0 flex-wrap items-center gap-0.5"><slot name="tools"/></div>
      <div class="ml-auto flex shrink-0 items-center gap-3"><slot name="actions"/></div>
    </div>
  </div>
</template>
<script setup>
// The shared surface deliberately owns no transport, permissions or send logic.
defineProps({privateNote:Boolean})
</script>
