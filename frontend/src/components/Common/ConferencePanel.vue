<template>
  <Teleport to="body">
    <section v-if="incoming&&!active" class="fixed bottom-24 right-4 z-[56] flex max-w-[calc(100vw-2rem)] items-center gap-2 rounded-xl border bg-surface-base p-3 shadow-xl" role="status">
      <span class="lucide-users size-5 text-ink-green-3"/>
      <div class="min-w-0 flex-1">
        <p class="text-sm font-medium">{{ __('Conference invitation') }}</p>
        <p class="truncate text-xs text-ink-gray-6">{{ incoming.title }} · {{ incoming.host_name }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Accept to share audio with the participants.') }}</p>
        <ErrorMessage :message="error"/>
      </div>
      <Button theme="green" variant="solid" :label="__('Join')" :loading="busy" @click="api.accept()"/>
      <Button theme="red" variant="subtle" :label="__('Decline')" :disabled="busy" @click="api.decline()"/>
    </section>
  </Teleport>
  <section v-if="active" class="onechat-docked-call rounded-xl border bg-surface-base p-3 shadow-xl" :aria-label="__('Conference call')">
    <div class="flex items-center gap-2">
      <span class="lucide-users size-5 text-ink-green-3"/>
      <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ active.title }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Conference') }} · {{ __(active.status) }} · {{ joined }} / {{ active.capacity }}</p>
      </div>
      <Button variant="ghost" :icon="expanded?'lucide-minus':'lucide-chevron-up'" :label="expanded?__('Minimize'):__('Expand')" @click="expanded=!expanded"/>
    </div>
    <ErrorMessage :message="error"/>
    <p v-if="blocked&&active.status==='Connected'" class="mt-1 text-xs text-ink-gray-6">{{ __('Audio is paused until media state is confirmed.') }}</p>
    <div v-if="expanded" class="mt-2 space-y-2">
      <div v-for="p in active.participants" :key="p.user" class="flex items-center gap-2 rounded-md bg-surface-gray-1 px-2 py-1.5">
        <span :class="p.muted?'lucide-mic-off':'lucide-user-round'" class="size-4 text-ink-gray-6"/>
        <div class="min-w-0 flex-1"><p class="truncate text-sm">{{ p.self?__('You'):p.name }}</p>
          <p class="text-xs text-ink-gray-5">{{ p.held?__('On hold'):__(p.status) }}</p>
        </div>
        <Button v-if="active.host&&!p.self&&live.has(p.status)" size="sm" variant="ghost" icon="lucide-user-minus" :label="__('Remove participant')" :disabled="busy" @click="api.remove(p.user)"/>
      </div>
    </div>
    <audio ref="audio" autoplay playsinline controls v-show="expanded&&!active.held&&!blocked" class="mt-2 w-full"/>
    <Button v-if="expanded&&playbackBlocked" variant="subtle" :label="__('Play remote audio')" @click="play"/>
    <div v-if="active.status==='Connected'" class="mt-2 flex flex-wrap gap-2">
      <Button variant="subtle" :icon-left="active.muted?'lucide-mic-off':'lucide-mic'" :label="active.muted?__('Unmute'):__('Mute')" :disabled="busy" @click="api.command(active.muted?'unmute':'mute')"/>
      <Button variant="subtle" :icon-left="active.held?'lucide-play':'lucide-pause'" :label="active.held?__('Resume'):__('Hold')" :disabled="busy" @click="api.command(active.held?'resume':'hold')"/>
      <Button v-if="active.host&&reserved<active.capacity" variant="subtle" icon-left="lucide-user-plus" :label="__('Add participant')" :disabled="busy" @click="openRoster"/>
      <Button variant="subtle" :label="__('Conversation')" @click="router.push({name:'InternalConversations',params:{thread:active.thread}})"/>
    </div>
    <Button class="mt-2 w-full" theme="red" variant="solid" icon-left="lucide-phone-off" :label="active.host?__('End conference'):__('Leave conference')" @click="api.leave()"/>
  </section>
  <ResponsiveDialog v-model:open="rosterOpen" :title="__('Add participant')" size="sm">
    <div class="space-y-2">
      <p class="text-xs text-ink-gray-6">{{ __('Only available members of this conversation can be invited. They must accept before hearing audio.') }}</p>
      <p v-if="rosterBusy" class="text-sm">{{ __('Loading members…') }}</p>
      <p v-else-if="!roster.length" class="text-sm">{{ __('No available members to invite.') }}</p>
      <Button v-for="p in roster" :key="p.user" class="w-full justify-start" variant="subtle" icon-left="lucide-user-plus" :label="p.name" :disabled="busy" @click="add(p.user)"/>
      <ErrorMessage :message="rosterError||error"/>
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import {computed,ref,watch,onMounted,onBeforeUnmount,nextTick} from 'vue'
import {Button,ErrorMessage} from 'frappe-ui'
import {useRouter} from 'vue-router'
import {useConferenceCall} from '@/composables/useConferenceCall'
import {useSocket} from '@/data/socket'
import {ringIncoming} from '@/data/notifications'
import {translate as __} from '@/translation'
import ResponsiveDialog from './ResponsiveDialog.vue'
const api=useConferenceCall(),router=useRouter()
const {active,incoming,busy,blocked,remote,error}=api
const live=new Set(['Invited','Connecting','Connected','Closing'])
const joined=computed(()=>active.value?.participants.filter(p=>p.status==='Connected').length||0)
const reserved=computed(()=>active.value?.participants.filter(p=>live.has(p.status)).length||0)
const expanded=ref(true),audio=ref(null),playbackBlocked=ref(false)
const rosterOpen=ref(false),rosterBusy=ref(false),rosterError=ref(''),roster=ref([])
async function openRoster(){
 rosterOpen.value=true;rosterBusy.value=true;rosterError.value='';roster.value=[]
 try{roster.value=await api.roster()}catch{rosterError.value='Could not load conversation members.'}
 finally{rosterBusy.value=false}
}
async function add(user){if(await api.invite(user))rosterOpen.value=false}
async function play(){
 const a=audio.value;if(!a||!remote.value)return
 try{await a.play();if(audio.value===a)playbackBlocked.value=false}catch{if(audio.value===a)playbackBlocked.value=true}
}
watch([remote,audio],async()=>{await nextTick();if(audio.value){audio.value.srcObject=remote.value;if(remote.value)void play()}})
watch(()=>active.value?.name,key=>{if(!key)rosterOpen.value=false})
let socket,timer,ring,desktop,alive=true
function refresh(){void api.refresh()}
function accessChanged(){void api.accessChanged()}
function leaving(e){if(active.value||busy.value){e.preventDefault();e.returnValue=''}}
watch(()=>incoming.value?.name,key=>{
 clearInterval(ring);desktop?.close();desktop=null
 if(key){const open=()=>router.push({name:'InternalConversations',params:{thread:incoming.value?.thread}})
  desktop=ringIncoming('conference-'+key,open,true);ring=setInterval(()=>ringIncoming('conference-'+key,open),5000)}
})
onMounted(async()=>{
 await api.status();if(!alive)return
 socket=useSocket();socket.on('onechat_conference',refresh);socket.on('onechat_internal_access_changed',accessChanged);socket.on('onechat_agent_access_changed',accessChanged);socket.on('connect',accessChanged)
 window.addEventListener('beforeunload',leaving)
 let n=0;timer=setInterval(()=>{if(active.value)void api.poll();else if(++n%3===0)void api.refresh();if(n&&n%30===0&&!active.value)void api.status()},2000)
 refresh()
})
onBeforeUnmount(()=>{alive=false;clearInterval(timer);clearInterval(ring);desktop?.close();socket?.off('onechat_conference',refresh);socket?.off('onechat_internal_access_changed',accessChanged);socket?.off('onechat_agent_access_changed',accessChanged);socket?.off('connect',accessChanged);window.removeEventListener('beforeunload',leaving);void api.leave()})
</script>
