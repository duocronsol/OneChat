<template>
  <header class="flex min-h-14 shrink-0 items-center gap-1 border-b bg-surface-base"
    :class="compact?'pl-1 pr-2':'px-3 sm:px-4'">
    <slot name="navigation"/>
    <slot name="avatar"/>
    <div class="ml-1.5 min-w-0 flex-1">
      <slot name="identity"/>
    </div>
    <div class="flex min-w-0 max-w-[72%] shrink-0 flex-wrap items-center justify-end gap-1">
      <slot name="actions"/>
    </div>
  </header>
</template>
<script setup>
defineProps({compact:Boolean})
</script>
