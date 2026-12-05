<template>
  <span v-if="items.length" class="inline-flex min-w-0 flex-wrap items-center justify-end gap-x-2 gap-y-0.5 text-2xs text-ink-gray-5" :title="__('WhatsApp delivery — confirmed provider states only')">
    <span class="inline-flex items-center gap-1"><span class="lucide-smartphone size-3 shrink-0" aria-hidden="true"/>{{ __('WhatsApp') }}</span>
    <span v-for="item in items" :key="item.state" class="inline-flex items-center gap-0.5" :class="item.state==='Failed'||item.state==='Unknown'?'text-ink-amber-3':''">
      <span :class="item.icon" class="size-3" aria-hidden="true"/>{{ __(item.label) }}<span v-if="item.count>1">({{ item.count }})</span>
    </span>
  </span>
</template>
<script setup>
import {computed} from 'vue'
import {translate as __} from '@/translation'
import {deliveryItems} from '@/utils/mirrorDelivery'
const props=defineProps({counts:{type:Object,default:null}})
const items=computed(()=>deliveryItems(props.counts))
</script>
