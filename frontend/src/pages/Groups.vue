<template>
  <main class="flex min-h-0 flex-1 flex-col bg-surface-base">
    <h1 class="sr-only">{{ __('Groups') }}</h1>
    <div class="flex shrink-0 flex-col gap-2 border-b border-outline-gray-1 px-3 py-2">
      <FormControl v-model="query" type="search" size="lg" :aria-label="__('Search groups and channels')"
        :placeholder="__('Search groups and channels')" />
      <div role="group" :aria-label="__('Team conversation filter')" class="flex flex-wrap gap-1">
        <Button v-for="item in modes" :key="item.value" size="lg" :label="__(item.label)"
          :variant="filter===item.value?'subtle':'ghost'" :aria-pressed="filter===item.value"
          @click="filter=item.value" />
      </div>
    </div>
    <div class="min-h-0 flex-1 overflow-y-auto p-3">
      <p v-if="busy" role="status" class="p-2 text-sm">{{ __('Loading team conversations…') }}</p>
      <div v-if="failed" class="flex flex-wrap items-center gap-2 p-2" role="alert">
        <span>{{ __('Some team conversations could not be loaded.') }}</span>
        <Button :label="__('Retry')" variant="subtle" @click="restart" />
      </div>
      <div v-if="!busy&&!failed&&!teams.pinned.length&&!teams.recent.length" class="p-3 text-sm text-ink-gray-6">
        {{ query ? __('No matching groups or channels.') : filter === 'mentions' ? __('No team mentions to show.') : __('No groups or channels to show.') }}
      </div>
      <template v-for="bucket in buckets" :key="bucket.key">
        <section v-if="teams[bucket.key].length" :aria-label="__(bucket.label)" class="pb-4">
          <h2 class="px-2 py-1 text-xs font-semibold text-ink-gray-6">{{ __(bucket.label) }}</h2>
          <InternalConversationRow v-for="thread in teams[bucket.key]" :key="thread.kind+':'+thread.name" :row="thread" />
        </section>
      </template>
      <div class="flex flex-wrap gap-2">
        <Button v-for="kind in moreKinds" :key="kind" variant="ghost"
          :label="kind==='Group'?__('More groups'):__('More channels')" :loading="sections[kind].loading"
          @click="load(kind, generation, true)" />
      </div>
    </div>
  </main>
</template>

<script setup>
import { computed, onBeforeUnmount, onMounted, reactive, ref, watch } from 'vue'
import { Button, FormControl, call } from 'frappe-ui'
import InternalConversationRow from '@/components/Inbox/InternalConversationRow.vue'
import { displayedTeams, mergeTeamPage, teamCursor, teamScope } from '@/utils/teamSurface'
import { useSocket } from '@/data/socket'
import { translate as __ } from '@/translation'

const modes=[{value:'all',label:'All teams'},{value:'channels',label:'Channels'},{value:'mentions',label:'@Mentions'}]
const buckets=[{key:'pinned',label:'Pinned'},{key:'recent',label:'Recent'}]
const filter=ref('all'), query=ref('')
const sections=reactive({Group:state(),Channel:state()})
const teams=computed(()=>displayedTeams(sections,filter.value))
const activeKinds=computed(()=>teamScope(filter.value,query.value).kinds)
const busy=computed(()=>activeKinds.value.some(kind=>sections[kind].loading))
const failed=computed(()=>activeKinds.value.some(kind=>sections[kind].failed))
const moreKinds=computed(()=>activeKinds.value.filter(kind=>sections[kind].next))
let generation=0, timer, socket
function state(){return {rows:[],next:null,loading:false,failed:false}}
async function load(kind,version,more=false){
  const scope=teamScope(filter.value,query.value)
  const section=sections[kind]
  if(version!==generation||!scope.kinds.includes(kind)||section.loading||(more&&!section.next))return
  section.loading=true;section.failed=false
  try{
    const result=await call('onechat.collaboration.api.list_threads',{kind,view:scope.view,query:scope.query,...(more?section.next:{})})
    if(version!==generation)return
    section.rows=mergeTeamPage(more?section.rows:[],result?.rows,kind)
    section.next=teamCursor(result?.next)
  }catch{
    if(version===generation){section.rows=[];section.next=null;section.failed=true}
  }finally{if(version===generation)section.loading=false}
}
function restart(){
  clearTimeout(timer)
  const version=++generation
  sections.Group=state();sections.Channel=state()
  timer=setTimeout(()=>activeKinds.value.forEach(kind=>void load(kind,version)),180)
}
function refreshVisible(){if(document.visibilityState==='visible')restart()}
watch([filter,query],restart,{immediate:true,flush:'sync'})
onMounted(()=>{
  document.addEventListener('visibilitychange',refreshVisible)
  socket=useSocket()
  socket.on('onechat_internal_access_changed',restart)
  socket.on('connect',refreshVisible)
})
onBeforeUnmount(()=>{++generation;clearTimeout(timer);socket?.off('onechat_internal_access_changed',restart);socket?.off('connect',refreshVisible);document.removeEventListener('visibilitychange',refreshVisible)})
</script>
