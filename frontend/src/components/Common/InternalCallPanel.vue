<template>
  <Teleport to="body">
    <section v-if="incoming&&!active" class="fixed bottom-24 right-4 z-[56] flex max-w-[calc(100vw-2rem)] items-center gap-2 rounded-xl border bg-surface-base p-3 shadow-xl" role="status">
      <span class="lucide-phone-incoming size-5 text-ink-green-3"/>
      <div class="min-w-0 flex-1"><p class="text-sm font-medium">{{ __('Incoming internal call') }}</p><p class="truncate text-xs text-ink-gray-6">{{ incoming.peer_name }}</p><ErrorMessage :message="error"/></div>
      <Button theme="green" variant="solid" :label="__('Answer')" :loading="busy" @click="accept"/>
      <Button theme="red" variant="subtle" :label="__('Decline')" :disabled="busy" @click="reject"/>
    </section>
    <section v-if="active" class="fixed bottom-4 right-4 z-[60] w-[min(330px,calc(100vw-2rem))] rounded-xl border bg-surface-base p-3 shadow-xl" :aria-label="__('Internal voice call')">
      <div class="flex items-center gap-2"><span class="lucide-phone-call size-5 text-ink-green-3"/><div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ active.peer_name }}</p><p class="text-xs text-ink-gray-5">{{ __(active.status) }}<span v-if="active.status==='Connected'"> · {{ elapsedLabel(elapsed) }}</span></p></div><Button variant="ghost" :icon="expanded?'lucide-minus':'lucide-chevron-up'" :label="expanded?__('Minimize'):__('Expand')" @click="expanded=!expanded"/></div>
      <ErrorMessage :message="error"/>
      <audio ref="audio" v-show="expanded" autoplay playsinline controls class="mt-2 w-full"/>
      <Button v-if="expanded && playbackBlocked" class="mt-2 w-full" variant="subtle" :label="__('Play remote audio')" @click="playAudio"/>
      <div v-if="expanded && active.status==='Connected'" class="mt-2">
        <label for="internal-call-mic" class="block text-xs text-ink-gray-6">{{ __('Microphone') }}</label>
        <select id="internal-call-mic" class="mt-1 w-full rounded border bg-surface-base px-2 py-1 text-sm" :value="microphone" :disabled="switching || !microphones.length" @change="api.selectMicrophone($event.target.value)">
          <option v-if="!microphones.some(d=>d.id===microphone)" value="" disabled>{{ __('Current microphone') }}</option>
          <option v-for="d in microphones" :key="d.id" :value="d.id">{{ d.label }}</option>
        </select>
        <ErrorMessage :message="mediaError ? __(mediaError) : ''"/>
      </div>
      <div v-if="expanded" class="mt-2 flex flex-wrap gap-2"><Button variant="subtle" :icon-left="muted?'lucide-mic-off':'lucide-mic'" :label="muted?__('Unmute'):__('Mute')" :disabled="active.status!=='Connected'" @click="toggleMute"/><Button variant="subtle" :label="__('Conversation')" @click="router.push({name:'InternalConversations',params:{thread:active.thread}})"/></div>
      <Button class="mt-2 w-full" theme="red" variant="solid" icon-left="lucide-phone-off" :label="__('End call')" @click="end"/>
    </section>
  </Teleport>
</template>
<script setup>
import {ref,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {useRouter} from 'vue-router'
import {Button,ErrorMessage} from 'frappe-ui'
import {useInternalCall} from '@/composables/useInternalCall'
import {useSocket} from '@/data/socket'
import {ringIncoming} from '@/data/notifications'
import {elapsedLabel} from '@/utils/internalMediaControls'
import {translate as __} from '@/translation'
const router=useRouter(),api=useInternalCall()
const {incoming,active,busy,muted,remote,error,accept,reject,end,toggleMute,microphones,microphone,switching,mediaError,elapsed}=api
const audio=ref(null),expanded=ref(true),playbackBlocked=ref(false)
let socket,timer,ring,desktop,alive=true
function refresh(){api.refresh()}
function revoke(){void api.revoke()}
async function recheck(){await api.status();if(!api.enabled.value)api.cleanup();else refresh()}
watch(()=>incoming.value?.name,key=>{
 clearInterval(ring);desktop?.close();desktop=null
 if(key){const open=()=>router.push({name:'InternalConversations',params:{thread:incoming.value?.thread}})
 desktop=ringIncoming('internal-'+key,open,true);ring=setInterval(()=>ringIncoming('internal-'+key,open),3000)}
})
async function playAudio(){
 const element=audio.value,source=remote.value
 if(!element||!source)return
 try{await element.play();if(audio.value===element&&remote.value===source)playbackBlocked.value=false}
 catch{if(audio.value===element&&remote.value===source)playbackBlocked.value=true}
}
watch([remote,audio],async()=>{await nextTick();playbackBlocked.value=false;if(audio.value){audio.value.srcObject=remote.value;if(remote.value)void playAudio()}})
function devicesChanged(){void api.refreshDevices()}
function leaving(e){if(active.value||busy.value){e.preventDefault();e.returnValue=''}}
onMounted(async()=>{await api.status();if(!alive)return;socket=useSocket();socket.on('onechat_internal_call',refresh);socket.on('onechat_agent_access_changed',revoke);socket.on('onechat_internal_access_changed',recheck);socket.on('connect',recheck);window.addEventListener('focus',recheck);window.addEventListener('beforeunload',leaving);navigator.mediaDevices?.addEventListener?.('devicechange',devicesChanged);let n=0;timer=setInterval(()=>{if(active.value)api.tick();else if(++n%3===0)api.refresh()},1000);refresh()})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);clearInterval(ring);desktop?.close();socket?.off('onechat_internal_call',refresh);socket?.off('onechat_agent_access_changed',revoke);socket?.off('onechat_internal_access_changed',recheck);socket?.off('connect',recheck);window.removeEventListener('focus',recheck);window.removeEventListener('beforeunload',leaving);navigator.mediaDevices?.removeEventListener?.('devicechange',devicesChanged);api.cleanup()})
</script>
