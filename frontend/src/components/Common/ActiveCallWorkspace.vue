<template>
  <div class="onechat-call-workspace fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] left-3 right-3 z-40 flex max-h-[65dvh] flex-col gap-2 sm:bottom-6 sm:left-auto sm:right-6 sm:w-[360px]">
    <header v-if="count" class="flex shrink-0 items-center gap-2 rounded-6 border border-outline-gray-2 bg-surface-base px-3 py-2 shadow-sm">
      <span class="lucide-phone-call size-4 text-ink-gray-6" aria-hidden="true"/>
      <span class="min-w-0 flex-1 text-sm font-medium">{{ __('Active calls') }} · {{ count }}</span>
      <Button size="sm" variant="ghost" icon-left="lucide-book-user" :label="__('Phonebook')" @click="ui.dialerDialog=!ui.dialerDialog"/>
      <Button size="sm" variant="ghost" icon-left="lucide-list-ordered" :label="__('Queue')" @click="router.push({name:'VoiceCalls',query:{queue:'personal'}})"/>
    </header>
    <div class="min-h-0 space-y-2 overflow-y-auto">
      <ActiveVoiceCall v-if="voiceEnabled" />
      <ActiveOutboundCall v-if="voiceEnabled" />
      <ActiveHandsetCall v-if="voiceEnabled" />
      <InternalCallPanel docked />
      <InternalCallPanel docked secondary />
      <ConferencePanel />
    </div>
  </div>
</template>
<script setup>
import {computed} from 'vue'
import {Button} from 'frappe-ui'
import {useRouter} from 'vue-router'
import {useUI} from '@/stores/ui'
import {useVoiceCall} from '@/composables/useVoiceCall'
import {useOutboundCall} from '@/composables/useOutboundCall'
import {useInternalCallSlot} from '@/composables/useInternalCall'
import {useHandsetCall} from '@/composables/useHandsetCall'
import {activeLegCount} from '@/utils/activeCallWorkspace'
import {translate as __} from '@/translation'
import ActiveVoiceCall from './ActiveVoiceCall.vue'
import ActiveOutboundCall from './ActiveOutboundCall.vue'
import ActiveHandsetCall from './ActiveHandsetCall.vue'
import InternalCallPanel from './InternalCallPanel.vue'
import ConferencePanel from './ConferencePanel.vue'
import {useConferenceCall} from '@/composables/useConferenceCall'
const props=defineProps({voiceEnabled:Boolean})
const inbound=useVoiceCall(),outbound=useOutboundCall(),internal=useInternalCallSlot(),internalSecondary=useInternalCallSlot(true),handset=useHandsetCall()
const conference=useConferenceCall()
const router=useRouter(),ui=useUI()
const count=computed(()=>activeLegCount({inbound:props.voiceEnabled?inbound.active.value||inbound.pending.value:null,background:props.voiceEnabled?inbound.background.value:null,outbound:props.voiceEnabled?outbound.active.value:null,handset:props.voiceEnabled?handset.active.value:null,internal:internal.active.value,internalSecondary:internalSecondary.active.value,conference:conference.active.value}))
</script>
<style scoped>
.onechat-call-workspace :deep(.onechat-docked-call) {
  position: relative !important; inset: auto !important; width: 100% !important; max-width: 100% !important; z-index: auto !important;
}
</style>
