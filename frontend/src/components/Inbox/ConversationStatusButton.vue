<template>
  <Dropdown v-if="options.length" :options="options" align="end">
    <Button :variant="compact ? 'ghost' : 'subtle'" :size="compact ? 'lg' : 'md'"
      :theme="compact ? undefined : look.theme" :icon="compact ? look.icon : undefined"
      :icon-left="compact ? undefined : look.icon" :icon-right="compact ? undefined : 'lucide-chevron-down'"
      :label="compact ? __('Status: {0}').format(__(status)) : __(status)"
      :tooltip="tooltip || __('Change status')" :loading="busy" />
  </Dropdown>
  <Button v-else variant="subtle" :theme="look.theme" :icon-left="look.icon"
    :label="__(status)" :tooltip="__('Conversation status')" disabled />
</template>
<script setup>
import { computed } from 'vue'
import { Button, Dropdown } from 'frappe-ui'
import { translate as __ } from '@/translation'
const props = defineProps({status:String, options:{type:Array,default:()=>[]}, compact:Boolean, busy:Boolean, tooltip:String})
const looks = {
  Open: {icon:'lucide-circle-dot',theme:'gray'},
  Pending: {icon:'lucide-clock',theme:'gray'},
  Resolved: {icon:'lucide-circle-check',theme:'green'}
}
const look = computed(()=>looks[props.status] || looks.Open)
</script>
