<template>
  <div class="mx-3 mt-2 rounded-lg border border-outline-gray-2 bg-surface-base p-3 sm:mx-6">
    <div class="flex items-start gap-2">
      <span class="lucide-smartphone size-5 shrink-0 text-ink-gray-6"/>
      <div class="min-w-0 flex-1">
        <p class="font-medium">{{ __('WhatsApp synchronization') }}</p>
        <p class="mt-1 text-xs text-ink-gray-6">{{ __(sync.delivery_enabled?'Both agents consented — delivery active':labels[sync.state]||labels.off) }}</p>
      </div>
      <Button variant="ghost" icon="lucide-x" :label="__('Close')" @click="$emit('close')"/>
    </div>
    <div v-if="!sync.delivery_enabled" class="mt-2 rounded-md border border-outline-gray-2 bg-surface-gray-2 p-2 text-xs">
      <p class="font-medium">{{ __('WhatsApp delivery is not active') }}</p>
      <p class="mt-1 text-ink-gray-6">{{ __('Consent is saved, but messages will only appear inside OneChat until administrators have qualified the account and released delivery.') }}</p>
    </div>
    <div v-else class="mt-2 rounded-md bg-surface-gray-2 p-2 text-xs">
      <p class="font-medium">{{ __('WhatsApp delivery active for new text messages') }}</p>
      <p class="mt-1 text-ink-gray-6">{{ __('Both recipients need an open WhatsApp messaging window. On WhatsApp, reply by quoting a OneChat message; unquoted replies are not linked to this conversation.') }}</p>
    </div>
    <p class="mt-2 text-xs text-ink-gray-5">{{ __('Both agents must consent. Only future shared messages can be mirrored. Private notes and earlier history stay in OneChat.') }}</p>
    <div v-if="!sync.self_consented&&!['stale','renewal_required'].includes(sync.state)" class="mt-3 space-y-2">
      <FormControl v-if="accounts.length&&!sync.account" v-model="account" type="select" :label="__('Business account')" :options="choices" :disabled="busy"/>
      <p v-if="!accounts.length&&!loading" class="text-sm text-ink-gray-6">{{ __('Verify your number and request messaging in Profile first.') }}</p>
      <Button v-if="accounts.length" variant="solid" :label="sync.state==='requested'?__('Agree to future sync'):__('Request WhatsApp sync')" :disabled="!selected||loading||!accounts.includes(selected)" :loading="busy" @click="change('consent')"/>
    </div>
    <Button v-if="sync.state!=='off'" class="mt-2" variant="subtle" :label="__('Turn off sync request')" :disabled="busy" @click="change('disable')"/>
    <ErrorMessage class="mt-2" :message="error"/>
  </div>
</template>
<script setup>
import {ref,computed,onMounted,onBeforeUnmount} from 'vue'
import {Button,FormControl,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const props=defineProps({thread:{type:String,required:true},sync:{type:Object,required:true}})
const emit=defineEmits(['close','changed'])
const account=ref(''),accounts=ref([]),busy=ref(false),loading=ref(true),error=ref('')
const choices=computed(()=>accounts.value.map(value=>({value,label:value})))
const selected=computed(()=>props.sync.account||account.value)
const labels={off:'OneChat only',requested:'Waiting for both agents to consent',consented:'Both agents consented — delivery not active',renewal_required:'Delivery activation changed — turn off and obtain fresh consent from both agents',stale:'Endpoint or membership changed — turn off and request again'}
let alive=true
async function load(){
 try{const r=await call('onechat.collaboration.dm_sync.options',{thread:props.thread});if(!alive)return;accounts.value=r.accounts||[];account.value=accounts.value[0]||'';emit('changed',r.sync)}
 catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)loading.value=false}
}
async function change(action){
 if(busy.value)return;busy.value=true;error.value=''
 try{const r=await call('onechat.collaboration.dm_sync.change',{thread:props.thread,action,account:selected.value||null,expected_revision:props.sync.revision});if(alive)emit('changed',r)}
 catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}
}
onMounted(load)
onBeforeUnmount(()=>{alive=false})
</script>
