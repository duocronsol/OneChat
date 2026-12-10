<template>
  <section class="rounded-lg border border-outline-gray-2 p-4">
    <div class="flex items-start justify-between gap-3">
      <div><h3 class="font-semibold">{{ __('My WhatsApp endpoint') }}</h3>
        <p class="mt-1 text-sm text-ink-gray-6">{{ __('Register your personal WhatsApp number for message sync and eligible call handoff. Your number is not shown in the agent directory.') }}</p></div>
      <Badge :theme="readiness?.bridge_ready?'green':'gray'" :label="readiness?.bridge_ready?__('Bridge ready'):__('Setup required')"/>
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
          <p>{{ __('No administrator ownership approval is needed. Calling additionally requires account eligibility, provider permission and company policy.') }}</p>
        </div>
        <template v-if="current.account_available">
          <FormControl v-model="number" :label="current.verified?__('New WhatsApp number (optional)'):__('WhatsApp number (international format)')" placeholder="+971…" :disabled="busy"/>
          <label class="flex items-start gap-2 text-sm"><input v-model="message" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp message synchronization (separate conversation consent will still be required).') }}</span></label>
          <label class="flex items-start gap-2 text-sm"><input v-model="calling" type="checkbox" :disabled="busy" class="mt-0.5"/><span>{{ __('Request WhatsApp calling and device handoff (provider calling permission will still be required).') }}</span></label>
          <FormControl v-if="calling" type="select" v-model="preference" :label="__('Requested calling preference')" :options="modes" :disabled="busy"/>
          <div v-if="current.calling_readiness" class="rounded-md bg-surface-gray-2 p-3 text-xs space-y-1">
            <p>{{ __('Requested mode under company policy') }}: {{ modeLabel(current.calling_readiness.requested_mode) }}</p>
            <p>{{ __('Effective mode today') }}: {{ modeLabel(effectiveMode) }}</p>
            <p v-if="calling&&!readiness?.bridge_ready">{{ readinessReason || __('Mobile bridge is not available for this account.') }}</p>
            <p v-else-if="calling&&!freshPermission?.can_call">{{ __('Check your separate WhatsApp permission below.') }}</p>
            <p v-else-if="calling">{{ __('Local prerequisites and recent provider permission confirmed. Actual routing rechecks permissions and availability for each call.') }}</p>
          </div>
          <div v-if="current.verified && current.call_requested" class="rounded-md border border-outline-gray-2 p-3 space-y-2">
            <div class="flex items-center justify-between gap-2">
              <p class="font-medium text-sm">{{ __('WhatsApp call permission') }}</p>
              <Badge :theme="freshPermission?.can_call?'green':'gray'" :label="permissionLabel"/>
            </div>
            <p class="text-xs text-ink-gray-6">{{ __('Open the company’s business profile in WhatsApp and allow calls. Then check here using your verified personal number. The check does not ring you or send a message.') }}</p>
            <p v-if="freshPermission" class="text-xs text-ink-gray-5">{{ __('Observation only · expires after 60 seconds · permission may be revoked at any time.') }}</p>
            <p v-if="permissionReason" class="text-xs text-ink-gray-5">{{ permissionReason }}</p>
            <Button size="sm" variant="subtle" :label="__('Check Meta permission')" :loading="permissionBusy" :disabled="busy || permissionBusy" @click="checkPermission"/>
            <p class="text-xs text-ink-gray-5">{{ __('A permission check alone does not activate routing. Company policy, account qualification and a healthy media bridge must also permit it.') }}</p>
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
import { useSocket } from '@/data/socket'
const API='onechat.collaboration.endpoint_registry.'
const rows=ref([]),account=ref(''),number=ref(''),message=ref(false),calling=ref(false),preference=ref('inherit')
const loading=ref(true),busy=ref(false),error=ref(''),notice=ref(''),proof=ref(null)
const options=computed(()=>rows.value.map(r=>({label:r.account,value:r.account})))
const current=computed(()=>rows.value.find(r=>r.account===account.value))
const validNumber=computed(()=>/^\+[1-9][0-9]{6,14}$/.test(number.value.trim()))
const modes=[['inherit','Follow administrator settings'],['system_only','OneChat only'],['whatsapp_only','WhatsApp only'],['parallel','Ring both'],['system_first','OneChat first, then WhatsApp']].map(([value,label])=>({value,label:__(label)}))
let alive=true,proofTimer,checkingProof=false,permissionGeneration=0,permissionTimer,clockTimer
const permission=ref(null),permissionBusy=ref(false),permissionNow=ref(Date.now()/1000)
const readiness=computed(()=>permission.value?.local_readiness?permission.value:current.value?.calling_readiness)
const freshPermission=computed(()=>{
 const p=permission.value?.permission||(!permission.value?current.value?.calling_readiness?.permission:null)
 return p&&permissionNow.value>=p.checked_at&&permissionNow.value<p.valid_until?p:null
})
const effectiveMode=computed(()=>freshPermission.value?.can_call?readiness.value?.effective_mode||'system_only':'system_only')
const readinessReason=computed(()=>({mobile_schema_missing:__('Mobile calling schema is missing.'),mobile_account_not_approved:__('This business account is not qualified for customer-to-agent handset routing.'),mobile_workers_unavailable:__('Dedicated calling workers are unavailable.'),mobile_runtime_disabled:__('Mobile runtime is paused.'),mobile_media_unavailable:__('Signed media capability is unavailable.'),mobile_permission_required:__('Check your WhatsApp call permission.'),mobile_strict_not_enabled:__('WhatsApp-only routing is not qualified.'),mobile_system_preference:__('Company policy currently uses OneChat only.')})[readiness.value?.reason]||'')
const permissionLabel=computed(()=>freshPermission.value?.can_call?__('Calling permitted'):freshPermission.value?.status==='no_permission'?__('Permission not granted'):freshPermission.value?__('Calling unavailable'):__('Not checked'))
const permissionReason=computed(()=>({account_unavailable:__('Business account unavailable.'),ownership_required:__('Verify your personal WhatsApp number again.'),consent_required:__('Save your calling opt-in first.'),outbound_disabled:__('Ask your administrator to enable native outbound calling for this business account.'),registration_changed:__('Registration changed. Refresh your profile.'),permission_changed:__('Permission changed during the check. Check again.'),throttled:__('Check again in a few seconds.'),provider_restricted:__('Meta restricts business-initiated calling for this account.'),calling_disabled:__('Calling is disabled at Meta.'),quality_restricted:__('Meta has restricted calling.'),account_ineligible:__('The business account is not eligible.'),provider_throttled:__('Meta rate limit. Retry later.'),provider_error:__('Meta permission could not be checked.'),unavailable:__('Permission status unavailable.')})[permission.value?.reason||freshPermission.value?.reason]||'')
function resetPermission(){++permissionGeneration;permission.value=null;permissionBusy.value=false;clearTimeout(permissionTimer)}
async function checkPermission(){
 if(permissionBusy.value||busy.value||!current.value?.verified||!current.value?.call_requested)return
 const selected=account.value,revision=current.value.revision,epoch=++permissionGeneration
 permissionBusy.value=true;permission.value=null;clearTimeout(permissionTimer)
 try{
  const r=await call('onechat.calling.mobile_readiness.check',{account:selected,expected_revision:revision})
  if(!alive||epoch!==permissionGeneration||account.value!==selected||current.value?.revision!==revision)return
  permission.value=r;permissionNow.value=Date.now()/1000
  if(r.permission)permissionTimer=setTimeout(()=>{permissionNow.value=Date.now()/1000},Math.max(0,(r.permission.valid_until-permissionNow.value)*1000)+100)
 }catch{if(alive&&epoch===permissionGeneration)permission.value={reason:'unavailable'}}
 finally{if(alive&&epoch===permissionGeneration)permissionBusy.value=false}
}
watch(()=>[account.value,current.value?.revision,current.value?.verified,current.value?.call_requested],resetPermission)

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
let socket
function onPermissionChanged(){resetPermission();permission.value={reason:'permission_changed'}}
onMounted(()=>{clockTimer=setInterval(()=>permissionNow.value=Date.now()/1000,1000);socket=useSocket();socket.on('onechat_mobile_permission_changed',onPermissionChanged);load()})
onBeforeUnmount(()=>{clearInterval(clockTimer);alive=false;number.value='';clearProof();resetPermission();socket?.off('onechat_mobile_permission_changed',onPermissionChanged)})
</script>
