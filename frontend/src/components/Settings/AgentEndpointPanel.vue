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
          <Badge :theme="current.verified?'green':current.state==='Pending'?'amber':'gray'" :label="current.state==='Pending'?__('Saved · verification pending'):__(current.state)"/>
        </div>
        <div v-if="current.state==='Pending'||current.verified" class="space-y-2 rounded-md border border-outline-gray-2 p-3 text-xs text-ink-gray-6">
          <p class="font-medium">{{ current.verified?__('WhatsApp ownership verified'):__('Verify your WhatsApp number') }}</p>
          <template v-if="!current.verified">
            <p>{{ __('Open WhatsApp and send the generated verification message from your registered number to the company number. The message expires after five minutes.') }}</p>
            <Button v-if="current.account_available" variant="solid" :label="proof?__('Generate new verification message'):__('Verify with WhatsApp')" :loading="busy" @click="begin"/>
            <a v-if="proof" :href="'https://wa.me/'+proof.number+'?text='+encodeURIComponent(proof.message)" target="_blank" rel="noopener noreferrer" class="block font-medium text-ink-blue-4 underline">{{ __('Open WhatsApp and send verification message') }}</a>
            <Button variant="subtle" :label="__('Check verification status')" :disabled="busy" @click="check()"/>
          </template>
          <p>{{ __('No administrator ownership approval is needed. WhatsApp message sync and mobile calling are still disabled until their routing and permission integration is ready.') }}</p>
        </div>
        <template v-if="current.account_available">
          <FormControl v-model="number" :label="current.verified?__('New WhatsApp number (optional)'):__('WhatsApp number (international format)')" placeholder="+971…" :disabled="busy"/>
          <label class="flex items-start gap-2 text-sm"><input v-model="message" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp message synchronization (separate conversation consent will still be required).') }}</span></label>
          <label class="flex items-start gap-2 text-sm"><input v-model="calling" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp calling and device handoff (provider calling permission will still be required).') }}</span></label>
          <FormControl v-if="calling" type="select" v-model="preference" :label="__('Requested calling preference')" :options="modes" :disabled="busy"/>
          <div v-if="current.calling_readiness" class="rounded-md bg-surface-gray-2 p-3 text-xs space-y-1">
            <p>{{ __('Requested mode under company policy') }}: {{ modeLabel(current.calling_readiness.requested_mode) }}</p>
            <p>{{ __('Effective mode today') }}: {{ modeLabel(current.calling_readiness.effective_mode) }}</p>
            <p v-if="calling">{{ __('Provider calling permission and media bridge are not confirmed.') }}</p>
          </div>
          <div class="flex flex-wrap gap-2">
            <Button v-if="current.verified" variant="solid" :label="__('Save preferences')" :loading="busy" :disabled="!!number.trim()" @click="savePreferences"/>
            <Button :variant="current.verified?'subtle':'solid'" :label="current.verified?__('Register new number'):__('Save registration request')" :loading="busy" :disabled="!validNumber" @click="save"/>
          </div>
        </template>
        <Button v-if="(current.state==='Pending'||current.verified)" variant="subtle" theme="red" :label="__('Withdraw request and remove number')" :disabled="busy" @click="withdraw"/>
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
const loading=ref(true),busy=ref(false),error=ref(''),notice=ref(''),proof=ref(null)
const options=computed(()=>rows.value.map(r=>({label:r.account,value:r.account})))
const current=computed(()=>rows.value.find(r=>r.account===account.value))
const validNumber=computed(()=>/^\+[1-9][0-9]{6,14}$/.test(number.value.trim()))
const modes=[['inherit','Follow administrator settings'],['system_only','OneChat only'],['whatsapp_only','WhatsApp only'],['parallel','Ring both'],['system_first','OneChat first, then WhatsApp']].map(([value,label])=>({value,label:__(label)}))
let alive=true,proofTimer,checkingProof=false
function clearProof(){proof.value=null;clearInterval(proofTimer)}
function reset(){number.value='';message.value=!!current.value?.message_requested;calling.value=!!current.value?.call_requested;preference.value=current.value?.call_preference||'inherit';notice.value=''}
watch(account,()=>{clearProof();reset()})
async function load(){loading.value=true;error.value='';try{const data=await call(API+'profile');if(!alive)return;rows.value=data.rows||[];if(!current.value)account.value=rows.value[0]?.account||'';reset()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)loading.value=false}}
async function change(method,args){if(busy.value||!current.value)return;const selected=account.value;busy.value=true;error.value='';notice.value='';try{const r=await call(API+method,{account:selected,expected_revision:current.value.revision,...args});if(!alive)return;rows.value=rows.value.map(row=>row.account===selected?{...row,...r}:row);clearProof();reset();notice.value=method==='revoke'?__('Request withdrawn.'):method==='save_preferences'?__('Preferences saved. Ownership remains verified; conversation consent may need renewal.'):__('Preference saved. Use Verify with WhatsApp to prove ownership.')}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
function modeLabel(mode){return modes.find(m=>m.value===mode)?.label||mode}
function savePreferences(){void change('save_preferences',{message_requested:message.value?1:0,call_requested:calling.value?1:0,call_preference:calling.value?preference.value:'inherit'})}
function save(){if(validNumber.value)void change('request_registration',{number:number.value.trim(),message_requested:message.value?1:0,call_requested:calling.value?1:0,call_preference:calling.value?preference.value:'inherit'})}
function withdraw(){clearProof();void change('revoke',{})}
async function begin(){
 if(busy.value||!current.value)return
 const selected=account.value;busy.value=true;error.value='';clearProof()
 try{const r=await call('onechat.collaboration.endpoint_proof.begin',{account:selected,expected_revision:current.value.revision})
 if(!alive||account.value!==selected)return
 rows.value=rows.value.map(row=>row.account===selected?{...row,...r.registration}:row);proof.value=r;proofTimer=setInterval(()=>void check(true),3000)
 }catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}
}
async function check(silent=false){
 if(busy.value||checkingProof)return
 if(proof.value&&Date.now()/1000>=proof.value.expires_at){clearProof();notice.value=__('Verification message expired. Generate a new one.');return}
 const selected=account.value;checkingProof=true;if(!silent)busy.value=true
 try{const r=await call(API+'profile');if(!alive||selected!==account.value)return
 rows.value=r.rows||[]
 if(current.value?.verified){clearProof();notice.value=__('WhatsApp number verified.')}
 }catch(e){if(alive&&!silent)error.value=errorMessage(e)}finally{checkingProof=false;if(alive&&!silent)busy.value=false}
}
onMounted(load)
onBeforeUnmount(()=>{alive=false;number.value='';clearProof()})
</script>
