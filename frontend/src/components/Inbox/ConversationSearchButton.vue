<template>
  <Button variant="ghost" :size="compact?'lg':'sm'" icon="lucide-search"
    :label="__('Search in conversation')" :tooltip="__('Search in conversation (Ctrl+F)')"
    :aria-pressed="active" :class="{'bg-surface-gray-3':active}" @click="$emit('toggle')"/>
</template>
<script setup>
import {Button} from 'frappe-ui'
import {translate as __} from '@/translation'
defineProps({compact:Boolean,active:Boolean})
defineEmits(['toggle'])
</script>
