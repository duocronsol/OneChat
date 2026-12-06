<template>
  <Button variant="ghost" :size="compact?'lg':'md'" icon="lucide-phone" :label="__('Outbound calling permission')" :tooltip="__('Check outbound calling permission')" @click="show" />
  <ResponsiveDialog v-model:open="open" :title="__('Outbound calling')" size="sm">
    <div class="flex flex-col gap-3 text-sm">
      <p>{{ title }}</p>
      <p v-if="loading" class="text-ink-gray-5">{{ __('Checking Meta…') }}</p>
      <template v-else-if="result">
        <Badge :theme="result.can_call?'green':'gray'" :label="label" />
        <template v-if="result.can_call">
          <p>{{ result.outbound_ready ? __('Meta currently permits a call to this contact.') : __('Meta currently permits a call, but outbound calling is not enabled for this account or media service.') }}</p>
          <Button v-if="result.outbound_ready" variant="solid" icon-left="lucide-phone-outgoing" :label="__('Call customer')" :loading="dialing" :disabled="sending" @click="dial" />
        </template>
        <template v-else-if="result.can_request">
          <p>{{ result.request_ready ? __('You can ask this customer for permission to call.') : __('A request is not available locally. The account may be disabled, the message window closed, or the cooldown active.') }}</p>
          <template v-if="result.request_ready">
            <FormControl v-model="body" type="textarea" :label="__('Permission request message')" :disabled="sending"/>
            <p class="text-xs text-ink-gray-5">{{ __('The customer can grant, decline or ignore this request. Sending does not grant permission.') }}</p>
            <Button variant="solid" :label="__('Send permission request')" :loading="sending" :disabled="!body.trim() || body.length>1024 || dialing" @click="requestPermission" />
          </template>
        </template>
        <p v-else>{{ __('Calling is not currently available. Permission, account eligibility or provider limits may apply.') }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Permission is checked live and may change. No call or message is sent by this check.') }}</p>
      </template>
      <p v-if="notice" class="text-sm text-ink-gray-6" role="status">{{ notice }}</p>
      <ErrorMessage :message="error" />
    </div>
    <template #actions><Button :label="__('Check again')" :loading="loading" :disabled="sending || dialing" @click="check" /><Button :label="__('Close')" variant="ghost" @click="open=false" /></template>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, ref, watch, onBeforeUnmount, onMounted } from 'vue'
import { Badge, Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { translate as __ } from '@/translation'
import { useOutboundCall } from '@/composables/useOutboundCall'
import { useSocket } from '@/data/socket'
const props=defineProps({ contact:{type:String,required:true},title:{type:String,default:''},compact:Boolean })
const open=ref(false),loading=ref(false),result=ref(null),error=ref('')
let generation=0
const dialing=ref(false),outbound=useOutboundCall(),sending=ref(false),notice=ref('')
const body=ref(__('May we call you on WhatsApp to help with your request?'))
async function requestPermission(){
 if(sending.value||!result.value?.request_ready)return
 const current=generation,contact=props.contact
 sending.value=true;error.value='';notice.value=''
 try{
  const response=await call('onechat.calling.permission_request.send',{contact_name:contact,body:body.value,confirm:'SEND'})
  if(current!==generation||contact!==props.contact)return
  result.value={...result.value,request_ready:false}
  notice.value=response.status==='sent'?__('Permission request sent. Check permission again after the customer responds.'):response.status==='cooldown'?__('A recent request is already recorded.'):__('Delivery could not be confirmed. Do not resend immediately.')
 }catch{if(current===generation)error.value=__('Unable to send the permission request. Check the contact and account settings.')}
 finally{sending.value=false}
}
async function dial(){if(dialing.value||!result.value?.outbound_ready)return;dialing.value=true;const current=generation,contact=props.contact;try{if(await outbound.start(contact)&&current===generation)open.value=false}catch(e){if(current===generation)error.value=__('Unable to start the call. Check your availability and microphone.')}finally{dialing.value=false}}
const label=computed(()=>result.value?.status==='throttled'?__('Please retry in a few seconds'):result.value?.can_call?__('Calling permitted'):result.value?.status==='no_permission'?__('Permission not granted'):result.value?.status==='temporary'||result.value?.status==='permanent'?__('Permission exists — calling restricted'):__('Unavailable'))
function reset(){generation++;loading.value=false;result.value=null;error.value='';notice.value='';body.value=__('May we call you on WhatsApp to help with your request?')}
watch(()=>props.contact,()=>{open.value=false;reset()})
watch(open,value=>{if(!value)reset()})
let socket
function permissionChanged(){
 if(!open.value)return
 generation++;loading.value=false;result.value=null;error.value=''
 notice.value=__('Call permission may have changed. Check again before placing a call.')
}
onMounted(()=>{socket=useSocket();socket.on('onechat_call_permission_changed',permissionChanged)})
onBeforeUnmount(()=>{socket?.off('onechat_call_permission_changed',permissionChanged);reset()})
function show(){open.value=true;check()}
async function check(){
  if(loading.value||sending.value||dialing.value||!open.value)return
  const current=++generation,contact=props.contact
  loading.value=true;result.value=null;error.value='';notice.value=''
  try{const row=await call('onechat.calling.outbound_preflight.contact_permission',{contact_name:contact});if(current===generation&&contact===props.contact&&open.value)result.value=row}
  catch{if(current===generation)error.value=__('Unable to check calling permission.')}
  finally{if(current===generation)loading.value=false}
}
</script>
