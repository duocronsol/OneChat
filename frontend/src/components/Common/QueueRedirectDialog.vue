<template>
  <Dialog v-model="open" :options="{title:__('Redirect waiting call')}">
    <template #body-content>
      <p class="mb-3 text-sm text-ink-gray-6">{{ __('The caller stays in the original queue window. Your current call is not interrupted.') }}</p>
      <ErrorMessage :message="error"/>
      <FormControl v-model="type" type="select" :label="__('Destination type')" :options="[{label:__('Agent'),value:'agent'},{label:__('Team'),value:'team'}]" :disabled="busy"/>
      <FormControl v-model="target" class="mt-3" type="select" :label="__('Destination')" :options="options" :disabled="busy"/>
      <p v-if="!choices.length&&!busy" class="mt-2 text-xs text-ink-gray-5">{{ __('No eligible destinations') }}</p>
      <Button class="mt-3 w-full" variant="solid" :label="__('Redirect call')" :disabled="!valid||busy" :loading="busy" @click="send"/>
    </template>
  </Dialog>
</template>
<script setup>
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {Button,Dialog,ErrorMessage,FormControl,call} from 'frappe-ui'
import {errorMessage} from '@/utils/format'
import {translate as __} from '@/translation'
const props=defineProps({row:Object})
const open=defineModel('open',{type:Boolean,default:false})
const emit=defineEmits(['redirected'])
const busy=ref(false),error=ref(''),type=ref('agent'),target=ref(''),data=ref({agents:[],teams:[]})
const choices=computed(()=>type.value==='agent'?data.value.agents.map(r=>({label:r.label,value:r.user})):data.value.teams.map(t=>({label:t,value:t})))
const options=computed(()=>[{label:__('Select destination'),value:''},...choices.value])
const valid=computed(()=>props.row?.can_redirect&&target.value&&choices.value.some(r=>r.value===target.value))
let generation=0
watch(type,()=>{target.value=''})
watch([open,()=>props.row?.name,()=>props.row?.can_redirect],async ([show,name,allowed])=>{
 const g=++generation;busy.value=false;error.value='';target.value='';data.value={agents:[],teams:[]};type.value='agent'
 if(!show)return
 if(!name||!allowed){open.value=false;return}
 busy.value=true
 try{const r=await call('onechat.calling.queue_redirect.choices',{name});if(g===generation&&open.value)data.value={agents:r.agents||[],teams:r.teams||[]}}
 catch(e){if(g===generation)error.value=errorMessage(e)}
 finally{if(g===generation)busy.value=false}
})
async function send(){
 if(!valid.value||busy.value)return
 const g=generation,name=props.row.name
 busy.value=true;error.value=''
 try{await call('onechat.calling.queue_redirect.redirect',{name,target_type:type.value,destination:target.value})
   emit('redirected',name)
   if(g===generation)open.value=false
 }catch(e){if(g===generation)error.value=errorMessage(e)}
 finally{if(g===generation)busy.value=false}
}
onBeforeUnmount(()=>{generation++})
</script>
