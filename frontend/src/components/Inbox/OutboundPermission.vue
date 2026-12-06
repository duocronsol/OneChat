<template>
  <Button variant="ghost" :size="compact?'lg':'md'" icon="lucide-phone" :label="__('Outbound calling permission')" :tooltip="__('Check outbound calling permission')" @click="show" />
  <ResponsiveDialog v-model:open="open" :title="__('Outbound calling')" size="sm">
    <div class="flex flex-col gap-3 text-sm">
      <p>{{ title }}</p>
      <p v-if="loading" class="text-ink-gray-5">{{ __('Checking Meta…') }}</p>
      <template v-else-if="result">
        <Badge :theme="result.can_call?'green':'gray'" :label="label" />
        <p v-if="result.can_call">{{ result.outbound_ready ? __('Meta currently permits a call to this contact.') : __('Meta currently permits a call to this contact. Outbound calling is not enabled for this account or media service.') }}</p>
        <Button v-if="result.can_call && result.outbound_ready" variant="solid" icon-left="lucide-phone-outgoing" :label="__('Call customer')" :loading="dialing" @click="dial" />
        <p v-else-if="result.can_request">{{ __('Meta allows a new permission request. Sending requests from this panel is not enabled yet.') }}</p>
        <p v-else>{{ __('Calling is not currently available. Permission, account eligibility or provider limits may apply.') }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Permission is checked live and may change. No call or message is sent by this check.') }}</p>
      </template>
      <ErrorMessage :message="error" />
    </div>
    <template #actions><Button :label="__('Check again')" :loading="loading" @click="check" /><Button :label="__('Close')" variant="ghost" @click="open=false" /></template>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, ref, watch, onBeforeUnmount } from 'vue'
import { Badge, Button, ErrorMessage, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { translate as __ } from '@/translation'
import { useOutboundCall } from '@/composables/useOutboundCall'
const props=defineProps({ contact:{type:String,required:true},title:{type:String,default:''},compact:Boolean })
const open=ref(false),loading=ref(false),result=ref(null),error=ref('')
let generation=0
const dialing=ref(false),outbound=useOutboundCall()
async function dial(){if(dialing.value||!result.value?.outbound_ready)return;dialing.value=true;const current=generation,contact=props.contact;try{if(await outbound.start(contact)&&current===generation)open.value=false}catch(e){if(current===generation)error.value=__('Unable to start the call. Check your availability and microphone.')}finally{dialing.value=false}}
const label=computed(()=>result.value?.status==='throttled'?__('Please retry in a few seconds'):result.value?.can_call?__('Calling permitted'):result.value?.status==='no_permission'?__('Permission not granted'):result.value?.status==='temporary'||result.value?.status==='permanent'?__('Permission exists — calling restricted'):__('Unavailable'))
function reset(){generation++;loading.value=false;result.value=null;error.value=''}
watch(()=>props.contact,()=>{open.value=false;reset()})
watch(open,value=>{if(!value)reset()})
onBeforeUnmount(reset)
function show(){open.value=true;check()}
async function check(){
  if(loading.value||!open.value)return
  const current=++generation,contact=props.contact
  loading.value=true;result.value=null;error.value=''
  try{const row=await call('onechat.calling.outbound_preflight.contact_permission',{contact_name:contact});if(current===generation&&contact===props.contact&&open.value)result.value=row}
  catch{if(current===generation)error.value=__('Unable to check calling permission.')}
  finally{if(current===generation)loading.value=false}
}
</script>
