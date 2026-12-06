<template>
  <section v-if="active || error" class="fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] left-3 right-3 z-40 flex flex-col gap-2 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:bottom-6 sm:left-auto sm:right-6 sm:w-[360px]" :aria-label="__('Outgoing WhatsApp call')">
    <div class="flex items-center gap-2">
      <span class="lucide-phone-outgoing size-5 text-ink-green-3" aria-hidden="true"/>
      <div class="min-w-0 flex-1">
        <p class="truncate font-medium">{{ active?.contact || __('Outgoing call') }}</p>
        <p v-if="active" class="text-xs text-ink-gray-5">{{ __(active.status) }} · {{ active.media_ready ? __('Audio connected') : __('Audio paused') }}</p>
      </div>
    </div>
    <ErrorMessage :message="error ? __(error) : ''"/>
    <audio ref="audio" autoplay playsinline/>
    <div v-if="active" class="flex flex-wrap gap-2">
      <Button size="sm" :label="muted?__('Unmute'):__('Mute')" :icon-left="muted?'lucide-mic-off':'lucide-mic'" :disabled="!active.media_ready" @click="toggleMute"/>
      <Button v-if="['Connected','Held'].includes(active.status)" size="sm" :label="active.status==='Held'?__('Resume'):__('Hold')" :loading="commanding" @click="control(active.status==='Held'?'resume':'hold')" />
      <Button size="sm" theme="red" variant="solid" icon-left="lucide-phone-off" :label="__('End call')" @click="stop"/>
    </div>
    <Button v-else size="sm" :label="__('Dismiss')" @click="error=''"/>
  </section>
</template>
<script setup>
import { ref,watch,nextTick,onBeforeUnmount,onMounted } from 'vue'
import { Button,ErrorMessage } from 'frappe-ui'
import { useOutboundCall } from '@/composables/useOutboundCall'
import { translate as __ } from '@/translation'
const {active,remote,muted,error,stop,control,commanding,toggleMute}=useOutboundCall(),audio=ref(null)
watch([remote,audio],async()=>{await nextTick();if(audio.value){audio.value.srcObject=remote.value;if(remote.value)audio.value.play().catch(()=>{})}})
function leaving(e){if(active.value){e.preventDefault();e.returnValue=''}}
onMounted(()=>window.addEventListener('beforeunload',leaving))
onBeforeUnmount(()=>{window.removeEventListener('beforeunload',leaving);void stop()})
</script>
