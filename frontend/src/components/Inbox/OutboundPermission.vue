<template>
  <Button v-if="!hideTrigger" variant="ghost" :size="compact?'lg':'md'" icon="lucide-phone" :label="__('Outbound calling permission')" :tooltip="__('Check outbound calling permission')" @click="show" />
  <ResponsiveDialog v-model:open="open" :title="__('Outbound calling')" size="sm">
    <div class="flex flex-col gap-3 text-sm">
      <p>{{ title }}</p>
      <p v-if="loading" class="text-ink-gray-5">{{ __('Checking Meta…') }}</p>
      <template v-else-if="result">
        <Badge :theme="result.can_call?'green':'gray'" :label="label" />
        <template v-if="result.can_call">
          <p>{{ result.outbound_ready ? __('Meta currently permits a call to this contact.') : __('Meta currently permits a call, but outbound calling is not enabled for this account or media service.') }}</p>
          <Button v-if="result.outbound_ready" variant="solid" icon-left="lucide-phone-outgoing"
            :label="holdDialReady?__('Hold and call customer'):__('Call customer')" :loading="dialing"
            :disabled="sending || inviting || (localCallBusy && !holdDialReady)" @click="dial" />
          <p v-if="holdDialReady" class="text-xs text-ink-gray-5">{{ __('Your current call will stay on hold. You can switch between calls after the customer answers.') }}</p>
          <p v-else-if="result.outbound_ready && localCallBusy" class="text-xs text-ink-gray-5">{{ __('Finish your current call first, or enable mixed calling for the same workline and select a different customer.') }}</p>
        </template>
        <template v-else-if="result.can_request">
          <p>{{ result.request_ready ? __('You can ask this customer for permission to call.') : __('A request is not available locally. The account may be disabled, the message window closed, or the cooldown active.') }}</p>
          <template v-if="result.request_ready">
            <FormControl v-model="body" type="textarea" :label="__('Permission request message')" :disabled="sending"/>
            <p class="text-xs text-ink-gray-5">{{ __('The customer can grant, decline or ignore this request. Sending does not grant permission.') }}</p>
            <Button variant="solid" :label="__('Send permission request')" :loading="sending" :disabled="!body.trim() || body.length>1024 || dialing" @click="requestPermission" />
          </template>
        </template>
        <p v-else>{{ reasonText }}</p>
        <p class="text-xs text-ink-gray-5">{{ __('Permission is checked live and may change. No call or message is sent by this check.') }}</p>
      </template>
      <div v-if="issue && invitation" class="border-t border-outline-gray-2 pt-3 flex flex-col gap-3">
        <div class="font-medium">{{ __('Invite customer to call') }}</div>
        <p class="text-ink-gray-6">{{ __('Connect the customer directly to this conversation’s assigned agent.') }}</p>
        <p v-if="!canReply || !invitation.enabled" class="text-ink-gray-5">{{ __('Call invitations are not available for this assignment or account.') }}</p>
        <p v-else-if="!invitation.open_window" class="text-ink-gray-5">{{ __('The WhatsApp reply window is closed.') }}</p>
        <template v-else>
          <FormControl type="textarea" v-model="inviteBody" :label="__('Invitation message')" />
          <Button variant="solid" icon-left="lucide-phone-incoming" :label="__('Send call invitation')" :loading="inviting" :disabled="sending || dialing || !inviteBody.trim() || inviteBody.length>1024" @click="sendInvite" />
        </template>
        <div v-if="invitation.history?.length" class="space-y-2 border-t pt-2">
          <p class="text-xs font-medium">{{ __('Recent calls and invitations') }}</p>
          <div v-for="row in invitation.history" :key="row.name" class="flex items-center justify-between gap-1 text-xs">
            <span>{{ __(row.call?.status || row.status) }} · {{ row.creation }}</span>
            <Button v-if="row.can_cancel && canReply" size="sm" :label="__('Cancel')" :disabled="inviting" @click="cancelInvite(row.name)" />
          </div>
        </div>
      </div>
      <div v-if="!issue && invitation" class="border-t border-outline-gray-2 pt-3 flex flex-col gap-3">
        <div class="font-medium text-ink-gray-9">{{ __('Invite customer to call') }}</div>
        <p class="text-ink-gray-6">{{ __('Send a WhatsApp button to connect the customer directly to an agent or team, without IVR when available.') }}</p>
        <p v-if="!invitation.enabled" class="text-ink-gray-5">{{ __(invitation.reason || 'Call invitations unavailable') }}</p>
        <p v-else-if="invitation.opted_out" class="text-ink-gray-5">{{ __('This contact has opted out.') }}</p>
        <p v-else-if="!invitation.open_window && !invitation.templates?.length" class="text-ink-gray-5">{{ __('The 24-hour message window is closed. An approved call template is required.') }}</p>
        <template v-else>
          <FormControl type="select" v-model="recipient" :label="__('Connect customer to')" :options="targetOptions" />
          <FormControl v-if="recipient.startsWith('agent:') && invitation.teams?.length" type="select" v-model="fallbackTeam" :label="__('If agent is unavailable')" :options="fallbackOptions" />
          <FormControl v-if="invitation.open_window" type="textarea" v-model="inviteBody" :label="__('Invitation message')" />
          <FormControl type="select" v-model="ttl" :label="__('Invitation validity')" :options="ttlOptions" />
          <FormControl v-if="!invitation.open_window" type="select" v-model="selectedTemplate" :label="__('Approved call template')" :options="invitation.templates" />
          <p v-if="!invitation.open_window && selectedTemplate" class="text-ink-gray-6">{{ invitation.templates.find(t=>t.value===selectedTemplate)?.body }}</p>
          <FormControl v-if="invitation.open_window" type="select" v-model="inviteMode" :label="__('Call button type')" :options="modeOptions" />
          <Button variant="solid" icon-left="lucide-phone-incoming" :label="__('Send call invitation')" :loading="inviting" :disabled="sending || dialing || !recipient || (invitation.open_window ? !inviteBody.trim() || inviteBody.length>1024 : !selectedTemplate)" @click="sendInvite" />
        </template>
        <div v-if="invitation.invitations?.length" class="flex flex-col gap-2 border-t border-outline-gray-2 pt-2">
          <div class="text-xs font-medium text-ink-gray-6">{{ __('Recent invitations') }}</div>
          <p class="text-xs text-ink-gray-5">{{ invitation.invitations.filter(r=>r.connected).length }} / {{ invitation.invitations.filter(r=>r.message).length }} {{ __('connected (recent invitations)') }}<span v-if="responseAverage!==null"> · {{ __('Average response') }} {{ responseAverage }}s</span></p>
          <div v-for="row in invitation.invitations" :key="row.name" class="flex items-center justify-between gap-2">
            <div class="min-w-0 text-xs"><span class="font-medium">{{ __(row.connected ? 'Connected' : row.status === 'Invited' ? ({read:'Read',delivered:'Delivered',failed:'Failed'}[row.message_status] || 'Sent') : row.status) }}</span><span class="block truncate text-ink-gray-5">{{ row.target_agent || row.target_team || __('Voice flow') }} · {{ row.expires_at }}</span></div>
            <Button v-if="row.can_cancel" size="sm" :label="__('Cancel')" :disabled="inviting" @click="cancelInvite(row.name)" />
          </div>
        </div>
      </div>
      <p v-if="notice" class="text-sm text-ink-gray-6" role="status">{{ notice }}</p>
      <ErrorMessage :message="error" />
    </div>
    <template #actions><Button :label="__('Check again')" :loading="loading" :disabled="sending || dialing || inviting" @click="check" /><Button :label="__('Close')" variant="ghost" @click="open=false" /></template>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, ref, watch, onBeforeUnmount, onMounted } from 'vue'
import { Badge, Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { translate as __ } from '@/translation'
import { useOutboundCall } from '@/composables/useOutboundCall'
import {useHandsetCall} from '@/composables/useHandsetCall'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useMixedCall } from '@/composables/useMixedCall'
import { useInternalCall } from '@/composables/useInternalCall'
import { useSocket } from '@/data/socket'
const props=defineProps({ contact:{type:String,required:true},issue:{type:String,default:''},canReply:{type:Boolean,default:true},title:{type:String,default:''},compact:Boolean,hideTrigger:Boolean })
const emit=defineEmits(['completed'])
const open=ref(false),loading=ref(false),result=ref(null),error=ref('')
let generation=0
const dialing=ref(false),outbound=useOutboundCall(),sending=ref(false),notice=ref('')
const inbound=useVoiceCall(),mixed=useMixedCall(),internal=useInternalCall()
const handset=useHandsetCall()
const localCallBusy=computed(()=>!!(handset.active.value||inbound.active.value||inbound.background.value||inbound.busy.value||outbound.active.value||outbound.busy.value||internal.active.value||internal.busy.value||mixed.switching.value))
const holdDialReady=computed(()=>mixed.canHoldDial(props.contact,result.value)||internal.canHoldDial(result.value))
const fallbackTeam=ref(''),selectedTemplate=ref(''),invitation=ref(null),recipient=ref(''),ttl=ref('30'),inviteMode=ref('native'),inviting=ref(false)
const inviteBody=ref(__('Please tap the button below to speak with our team.'))
const ttlOptions=[5,15,30,60,120,240,1440].map(n=>({label:n===1440?__('24 hours'):n+' '+__('minutes'),value:String(n)}))
const modeOptions=[{label:__('Native WhatsApp call button'),value:'native'},{label:__('WhatsApp call link (mobile)'),value:'link'}]
const responseAverage=computed(()=>{const rows=(invitation.value?.invitations||[]).filter(r=>r.connected&&Number.isFinite(r.response_seconds));return rows.length?Math.round(rows.reduce((sum,r)=>sum+r.response_seconds,0)/rows.length):null})
const fallbackOptions=computed(()=>[{label:__('Normal IVR'),value:''},...(invitation.value?.teams||[])])
const targetOptions=computed(()=>[...(invitation.value?.agents||[]).map(x=>({label:x.label,value:'agent:'+x.value})),...(invitation.value?.teams||[]).map(x=>({label:x.label+' ('+__('Team')+')',value:'team:'+x.value}))])
const reasonText=computed(()=>({provider_restricted:__('Meta restricts business-initiated calls for this account. Send a call invitation instead.'),calling_disabled:__('Calling is disabled on this WhatsApp number.'),quality_restricted:__('Meta temporarily restricted calling for account quality.'),account_ineligible:__('This account does not meet Meta calling requirements.'),provider_throttled:__('Meta is rate limiting permission checks. Try again later.'),agent_or_account_unavailable:__('Your calling account or agent access is unavailable.'),provider_error:__('Meta could not verify calling permission. You can check again.')})[result.value?.reason]||__('Calling is not currently available. Permission, account eligibility or provider limits may apply.'))
async function loadInvite(current=generation){
 try{const data=props.issue?await call('onechat.inbox.issue_workspace.call_options',{name:props.issue}):await call('onechat.calling.direct_invitation.options',{contact:props.contact});if(open.value&&current===generation){invitation.value=data;if(!recipient.value&&data.user)recipient.value='agent:'+data.user}}
 catch{if(open.value&&current===generation)invitation.value=null}
}
async function sendInvite(){
 if(inviting.value||(!props.issue&&!recipient.value)||(props.issue&&!props.canReply))return
 const current=generation, contact=props.contact, isTeam=recipient.value.startsWith('team:')
 inviting.value=true;error.value='';notice.value=''
 try{
  const row=props.issue?await call('onechat.inbox.issue_workspace.invite_call',{name:props.issue,message:inviteBody.value}):await call('onechat.calling.direct_invitation.send',{contact,body:inviteBody.value,ttl_minutes:Number(ttl.value),agent:isTeam?null:recipient.value.slice(6),team:isTeam?recipient.value.slice(5):null,fallback_team:isTeam?null:fallbackTeam.value||null,mode:invitation.value.open_window?inviteMode.value:'template',template:selectedTemplate.value||null,confirm:'SEND'})
  if(current!==generation||contact!==props.contact)return
  notice.value=row.status==='sent'?__('Call invitation sent. The customer can call directly.'):row.status==='native_unsupported'?__('Meta rejected the native button. Choose WhatsApp call link and send again after a short wait.'):__('Delivery could not be confirmed. Check the conversation before sending again.')
  if(props.issue && row.status==='sent')emit('completed')
  await loadInvite(current)
 }catch{if(current===generation)error.value=__('Unable to send invitation. Check account settings and the message window.')}
 finally{inviting.value=false}
}
async function cancelInvite(reference){
 try{if(props.issue)await call('onechat.inbox.issue_workspace.cancel_call_invitation',{name:props.issue,reference});else await call('onechat.calling.direct_invitation.cancel',{contact:props.contact,reference});await loadInvite()}catch{error.value=__('Unable to cancel this invitation.')}
}
const body=ref(__('May we call you on WhatsApp to help with your request?'))
async function requestPermission(){
 if(sending.value||!result.value?.request_ready)return
 const current=generation,contact=props.contact
 sending.value=true;error.value='';notice.value=''
 try{
  const response=await call('onechat.calling.permission_request.send',{contact_name:contact,body:body.value,confirm:'SEND',...(props.issue?{issue:props.issue}:{})})
  if(current!==generation||contact!==props.contact)return
  result.value={...result.value,request_ready:false}
  if(props.issue && response.status==='sent')emit('completed')
  notice.value=response.status==='sent'?__('Permission request sent. Check permission again after the customer responds.'):response.status==='cooldown'?__('A recent request is already recorded.'):__('Delivery could not be confirmed. Do not resend immediately.')
 }catch{if(current===generation)error.value=__('Unable to send the permission request. Check the contact and account settings.')}
 finally{sending.value=false}
}
async function dial(){
 if(dialing.value||!result.value?.outbound_ready||sending.value||inviting.value||(localCallBusy.value&&!holdDialReady.value))return
 const current=generation,contact=props.contact,permission=result.value,held=holdDialReady.value
 dialing.value=true;error.value=''
 try{if(await (held?(internal.canHoldDial(permission)?internal.holdAndDial(contact,permission,props.issue||null):mixed.holdAndDial(contact,permission,props.issue||null)):outbound.start(contact,null,props.issue||null))&&current===generation)open.value=false}
 catch(e){if(current===generation)error.value=held?__('Unable to start the second call. Resume your held call explicitly.'):__('Unable to start the call. Check your availability and microphone.')}
 finally{dialing.value=false}
}
const label=computed(()=>result.value?.status==='throttled'?__('Please retry in a few seconds'):result.value?.can_call?__('Calling permitted'):result.value?.status==='no_permission'?__('Permission not granted'):result.value?.status==='temporary'||result.value?.status==='permanent'?__('Permission exists — calling restricted'):__('Unavailable'))
function reset(){fallbackTeam.value='';selectedTemplate.value='';invitation.value=null;recipient.value='';ttl.value='30';inviteMode.value='native';inviteBody.value=__('Please tap the button below to speak with our team.');generation++;loading.value=false;result.value=null;error.value='';notice.value='';body.value=__('May we call you on WhatsApp to help with your request?')}
watch(()=>[props.contact,props.issue,props.canReply],()=>{open.value=false;reset()})
watch(open,value=>{if(!value)reset()})
let socket
function permissionChanged(){
 if(!open.value)return
 generation++;loading.value=false;result.value=null;error.value=''
 notice.value=__('Call permission may have changed. Check again before placing a call.')
}
let refreshTimer
function invitationChanged(event){if(event?.contact?.name&&event.contact.name!==props.contact)return;if(open.value&&!inviting.value){clearTimeout(refreshTimer);refreshTimer=setTimeout(()=>{if(open.value&&!inviting.value)loadInvite()},350)}}
onMounted(()=>{socket=useSocket();socket.on('onechat_call_permission_changed',permissionChanged);socket.on('onechat_call_activity',invitationChanged);socket.on('onechat_inbox',invitationChanged)})
onBeforeUnmount(()=>{clearTimeout(refreshTimer);socket?.off('onechat_call_permission_changed',permissionChanged);socket?.off('onechat_call_activity',invitationChanged);socket?.off('onechat_inbox',invitationChanged);reset()})
function show(){open.value=true;check()}
defineExpose({show})
async function check(){
  if(loading.value||sending.value||dialing.value||!open.value)return
  const current=++generation,contact=props.contact
  loading.value=true;result.value=null;error.value='';notice.value='';loadInvite(current)
  if(props.issue&&!props.canReply){loading.value=false;return}
  try{const row=await call('onechat.calling.outbound_preflight.contact_permission',{contact_name:contact,...(props.issue?{issue:props.issue}:{})});if(current===generation&&contact===props.contact&&open.value)result.value=row}
  catch{if(current===generation)error.value=__('Unable to check calling permission.')}
  finally{if(current===generation)loading.value=false}
}
</script>
