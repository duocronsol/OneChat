<template>
  <section v-if="active" class="onechat-docked-call fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] left-3 right-3 z-40 flex flex-col gap-2 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:bottom-6 sm:left-auto sm:right-6 sm:w-[360px]" :aria-label="__('WhatsApp handset call')">
    <div class="flex items-center gap-2">
      <span class="lucide-smartphone size-5 text-ink-green-3" aria-hidden="true"/>
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{active.contact||__('WhatsApp call')}}</p>
        <p class="text-xs text-ink-gray-5">{{__('On your WhatsApp handset')}} · {{stale?__('State unconfirmed'):__(active.status)}}</p>
      </div>
      <Button variant="ghost" :icon="expanded?'lucide-chevron-down':'lucide-chevron-up'" :label="expanded?__('Minimize'):__('Expand')" @click="expanded=!expanded"/>
    </div>
    <ErrorMessage :message="error"/>
    <p v-if="expanded" class="text-xs text-ink-gray-5">{{__('Audio and mute controls remain on your handset. Ending here closes the existing customer call, not a separate browser call.')}}</p>
    <div class="flex flex-wrap gap-2">
      <Button size="sm" icon-left="lucide-book-user" :label="__('Phonebook')" @click="ui.dialerDialog=!ui.dialerDialog"/>
      <Button v-if="active.contact&&expanded" size="sm" :label="__('Conversation')" @click="router.push({name:'Inbox',params:{contact:active.contact}})"/>
      <Button v-if="active.can_return && !active.returning" size="sm" :label="__('Move to browser')" :loading="returning" :disabled="stale || returning" @click="takeBack"/>
      <Badge v-if="active.returning" :label="__('Preparing browser handoff')"/>
      <Button v-if="active.status!=='Ending'" :disabled="active.returning || returning" size="sm" theme="red" variant="solid" :label="__('End call')" :loading="ending" @click="confirm=true"/>
      <Badge v-else :label="__('Ending — awaiting confirmation')"/>
    </div>
    <div v-if="confirm" class="space-y-2 border-t pt-2">
      <p class="text-sm">{{__('End the active handset and customer call?')}}</p>
      <div class="flex gap-2"><Button size="sm" theme="red" :loading="ending" :label="__('End call')" @click="hangup"/><Button size="sm" :label="__('Cancel')" @click="confirm=false"/></div>
    </div>
  </section>
</template>
<script setup>
import {ref,watch} from 'vue'
import {Button,Badge,ErrorMessage} from 'frappe-ui'
import {useRouter} from 'vue-router'
import {useUI} from '@/stores/ui'
import {useVoiceCall} from '@/composables/useVoiceCall'
import {useHandsetCall} from '@/composables/useHandsetCall'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const router=useRouter(),ui=useUI(),{active,stale,ending,end}=useHandsetCall()
const expanded=ref(true),confirm=ref(false),error=ref(''),returning=ref(false)
const voice=useVoiceCall()
async function takeBack(){if(!active.value?.can_return||returning.value)return;returning.value=true;error.value='';try{await voice.answer({...active.value,can_answer:true,handoff_return:true})}catch(e){error.value=errorMessage(e)}finally{returning.value=false}}
watch(()=>active.value?.name,()=>{expanded.value=true;confirm.value=false;error.value=''})
async function hangup(){const name=active.value?.name;if(!name)return;try{if(await end(name))confirm.value=false}catch(e){error.value=errorMessage(e)}}
</script>
