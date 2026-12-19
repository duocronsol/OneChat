<template>
  <section v-if="active || error" class="onechat-docked-call fixed left-3 right-3 z-40 flex flex-col gap-2 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:w-[360px]" :class="incomingPresent ? 'top-20 bottom-auto sm:top-auto sm:bottom-6 sm:left-6 sm:right-auto' : 'bottom-[calc(5rem+env(safe-area-inset-bottom))] sm:bottom-6 sm:left-auto sm:right-6'" :aria-label="__('Outgoing WhatsApp call')">
    <div class="flex items-center gap-2">
      <span class="lucide-phone-outgoing size-5 text-ink-green-3" aria-hidden="true"/>
      <div class="min-w-0 flex-1">
        <p class="truncate font-medium">{{ active?.contact || __('Outgoing call') }}</p>
        <p v-if="active" class="text-xs text-ink-gray-5">{{ __(active.status) }} · {{ active.media_ready && !holdBlocked ? __('Audio connected') : __('Audio paused') }}</p>
      </div>
      <Button v-if="active" variant="ghost" :icon="expanded?'lucide-chevron-down':'lucide-chevron-up'" :label="expanded?__('Minimize'):__('Expand')" @click="expanded=!expanded"/>
    </div>
    <ErrorMessage :message="mixed.error.value || (error ? __(error) : '')"/>
    <audio ref="audio" autoplay playsinline v-show="expanded && active"/>
    <div v-if="active" class="flex flex-wrap gap-2">
      <Button size="sm" :label="muted?__('Unmute'):__('Mute')" :icon-left="muted?'lucide-mic-off':'lucide-mic'" :disabled="!active.media_ready || holdBlocked" @click="toggleMute"/>
      <Button v-if="['Connected','Held'].includes(active.status)" size="sm" :label="active.status==='Held'?__('Resume'):__('Hold')" :loading="commanding" :disabled="attendedPending || mixed.switching.value || (active.status==='Held' && incomingPresent && inbound.active.value?.status!=='Held')" @click="control(active.status==='Held'?'resume':'hold')" />
      <Button v-if="!attendedPending&&mixed.canSwap()" size="sm" icon-left="lucide-arrow-right-left" :label="__('Switch calls')" @click="mixed.swap()"/>
      <Button size="sm" icon-left="lucide-book-user" :label="__('Phonebook')" @click="ui.dialerDialog=!ui.dialerDialog"/>
      <Button :disabled="attendedPending" size="sm" theme="red" variant="solid" icon-left="lucide-phone-off" :label="__('End call')" @click="stop"/>
    </div>
    <div v-if="active&&attendedPending" class="rounded-4 bg-surface-gray-2 p-2 text-xs">
      <p>{{ __('Attended transfer') }} · {{ __(active.attended_phase) }}</p>
      <Button v-if="['offered','preparing'].includes(active.attended_phase)" variant="ghost" size="sm" :label="__('Cancel transfer')" @click="api.cancelAttended()"/>
    </div>
    <Button v-else-if="active?.attended_enabled&&active.status==='Held'&&internal.active.value?.anchored&&internal.active.value.status==='Connected'" variant="solid" size="sm" :label="__('Transfer to consulting agent')" @click="api.beginAttended(internal.active.value.name)"/>
    <Button v-if="!active" size="sm" :label="__('Dismiss')" @click="error='';mixed.error.value=''"/>
    <Button v-if="expanded && (active?.issue || (active?.contact && active?.conversation_access))" variant="subtle" size="sm" :label="__('Open conversation')" @click="openConversation"/>
  </section>
</template>
<script setup>
import { ref,computed,watch,nextTick,onBeforeUnmount,onMounted } from 'vue'
import { Button,ErrorMessage } from 'frappe-ui'
import { useUI } from '@/stores/ui'
import { useRouter } from 'vue-router'
import { useOutboundCall } from '@/composables/useOutboundCall'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useInternalCall } from '@/composables/useInternalCall'
import { useMixedCall } from '@/composables/useMixedCall'
import { translate as __ } from '@/translation'
const api=useOutboundCall(),internal=useInternalCall()
const {active,remote,muted,error,stop,control,commanding,holdBlocked,toggleMute}=api,audio=ref(null)
const attendedPending=computed(()=>['offered','preparing','commit','abort'].includes(active.value?.attended_phase))
const inbound=useVoiceCall(),mixed=useMixedCall(),router=useRouter(),ui=useUI(),expanded=ref(true)
watch(()=>active.value?.name,()=>{expanded.value=true})
const incomingPresent=computed(()=>!!(inbound.active.value||inbound.pending.value))
watch([remote,audio],async()=>{await nextTick();if(audio.value){audio.value.srcObject=remote.value;if(remote.value)audio.value.play().catch(()=>{})}})
function openConversation(){
  if(active.value?.issue)router.push({name:'IssueWorkspace',params:{issue:active.value.issue},query:{from:'inbox'}})
  else if(active.value?.contact&&active.value?.conversation_access)router.push({name:'Inbox',params:{contact:active.value.contact}})
}
function leaving(e){if(active.value){e.preventDefault();e.returnValue=''}}
onMounted(()=>window.addEventListener('beforeunload',leaving))
onBeforeUnmount(()=>{window.removeEventListener('beforeunload',leaving);void stop()})
</script>
