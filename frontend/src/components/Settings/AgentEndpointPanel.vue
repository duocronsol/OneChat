<template>
  <section class="rounded-lg border border-outline-gray-2 p-4">
    <div class="flex items-start justify-between gap-3">
      <div><h3 class="font-semibold">{{ __('My WhatsApp endpoint') }}</h3>
        <p class="mt-1 text-sm text-ink-gray-6">{{ __('Register your personal WhatsApp number for future message sync and call handoff. Your number is not shown in the agent directory.') }}</p></div>
      <Badge theme="gray" :label="__('Activation not available')"/>
    </div>
    <div v-if="loading" class="mt-3 text-sm text-ink-gray-5">{{ __('Loading eligible business accounts…') }}</div>
    <div v-else-if="!rows.length" class="mt-3 text-sm text-ink-gray-5">{{ __('No eligible WhatsApp business accounts.') }}</div>
    <template v-else>
      <FormControl class="mt-4" type="select" :label="__('Business account')" :options="options" v-model="account" :disabled="busy"/>
      <div v-if="current" class="mt-3 space-y-3">
        <div class="flex items-center justify-between gap-2 rounded-md bg-surface-gray-2 p-3">
          <span class="text-sm">{{ current.number || __('No number registered') }}</span>
          <Badge :theme="current.state==='Pending'?'amber':'gray'" :label="current.state==='Pending'?__('Saved · verification pending'):__(current.state)"/>
        </div>
        <div v-if="current.state==='Pending'" class="space-y-1 rounded-md border border-outline-gray-2 p-3 text-xs text-ink-gray-6">
          <p class="font-medium">{{ __('No administrator approval request is waiting.') }}</p>
          <p>{{ __('1. Verify ownership of your WhatsApp number — verification is not available yet.') }}</p>
          <p v-if="current.call_requested">{{ __('2. The administrator must enable the calling policy and WhatsApp must grant calling permission — not available yet.') }}</p>
          <p>{{ __('Your preference is saved but does not change how calls ring today.') }}</p>
        </div>
        <template v-if="current.account_available">
          <FormControl v-model="number" :label="__('WhatsApp number (international format)')" placeholder="+971…" :disabled="busy"/>
          <label class="flex items-start gap-2 text-sm"><input v-model="message" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp message synchronization (separate conversation consent will still be required).') }}</span></label>
          <label class="flex items-start gap-2 text-sm"><input v-model="calling" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp calling and device handoff (provider calling permission will still be required).') }}</span></label>
          <FormControl v-if="calling" type="select" v-model="preference" :label="__('Requested calling preference')" :options="modes" :disabled="busy"/>
          <Button variant="solid" :label="__('Save registration request')" :loading="busy" :disabled="!validNumber" @click="save"/>
        </template>
        <Button v-if="current.state==='Pending'" variant="subtle" theme="red" :label="__('Withdraw request and remove number')" :disabled="busy" @click="withdraw"/>
      </div>
    </template>
    <ErrorMessage :message="error"/>
    <p class="mt-3 text-xs text-ink-gray-5" role="status">{{ notice || __('Saving a request does not verify ownership, send a WhatsApp message, or change your current call routing.') }}</p>
  </section>
</template>
<script setup>
import {computed,ref,watch,onMounted,onBeforeUnmount} from 'vue'
import {Badge,Button,FormControl,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const API='onechat.collaboration.endpoint_registry.'
const rows=ref([]),account=ref(''),number=ref(''),message=ref(false),calling=ref(false),preference=ref('inherit')
const loading=ref(true),busy=ref(false),error=ref(''),notice=ref('')
const options=computed(()=>rows.value.map(r=>({label:r.account,value:r.account})))
const current=computed(()=>rows.value.find(r=>r.account===account.value))
const validNumber=computed(()=>/^\+[1-9][0-9]{6,14}$/.test(number.value.trim()))
const modes=[['inherit','Follow administrator settings'],['system_only','OneChat only'],['whatsapp_only','WhatsApp only'],['parallel','Ring both'],['system_first','OneChat first, then WhatsApp']].map(([value,label])=>({value,label:__(label)}))
let alive=true
function reset(){number.value='';message.value=!!current.value?.message_requested;calling.value=!!current.value?.call_requested;preference.value=current.value?.call_preference||'inherit';notice.value=''}
watch(account,reset)
async function load(){loading.value=true;error.value='';try{const data=await call(API+'profile');if(!alive)return;rows.value=data.rows||[];if(!current.value)account.value=rows.value[0]?.account||'';reset()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)loading.value=false}}
async function change(method,args){if(busy.value||!current.value)return;const selected=account.value;busy.value=true;error.value='';notice.value='';try{const r=await call(API+method,{account:selected,expected_revision:current.value.revision,...args});if(!alive)return;rows.value=rows.value.map(row=>row.account===selected?{...row,...r}:row);reset();notice.value=method==='revoke'?__('Request withdrawn.'):__('Preference saved. Verification and activation are not yet available; no approval request has been submitted.')}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
function save(){if(validNumber.value)void change('request_registration',{number:number.value.trim(),message_requested:message.value?1:0,call_requested:calling.value?1:0,call_preference:calling.value?preference.value:'inherit'})}
function withdraw(){void change('revoke',{})}
onMounted(load)
onBeforeUnmount(()=>{alive=false;number.value=''})
</script>
