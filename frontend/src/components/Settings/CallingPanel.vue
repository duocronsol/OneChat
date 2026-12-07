<template>
  <div class="flex flex-col gap-5 pt-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 class="text-lg font-semibold text-ink-gray-9">{{ __('WhatsApp calling') }}</h3>
        <p class="text-sm text-ink-gray-6">{{ __('Incoming calls automatically match active published WhatsApp call triggers.') }}</p>
      </div>
      <Badge :theme="savedEnabled ? 'green' : 'gray'" :label="savedEnabled ? __('Enabled') : __('Disabled')" />
    </div>
    <ErrorMessage :message="error" />
    <div v-if="loading" class="text-sm text-ink-gray-5">{{ __('Loading calling settings…') }}</div>
    <template v-else>
      <div class="flex flex-col gap-4 rounded-6 border border-outline-gray-2 p-4">
        <div data-tour="calling-route">
          <p class="font-medium text-ink-gray-9">{{ __('Automatic incoming call route') }}</p>
          <p class="text-sm text-ink-gray-6">{{ flow || __('No verified matching route. Publish a matching incoming call trigger in Automation → Flows.') }}</p>
          <p class="mt-1 text-xs text-ink-gray-5">{{ __('Account-specific triggers take precedence. Set reusable voice flows to Only from another flow. Resolve equal-priority matches in Flow Builder.') }}</p>
        </div>
        <Switch v-model="enabled" :label="__('Enable incoming calls')" :disabled="busy" />
        <p class="text-sm text-ink-gray-6">{{ __('Saving an enabled account requires a successful live readiness check. Disabling does not change your messaging connection.') }}</p>
        <div class="grid gap-3 border-t border-outline-gray-1 pt-3 sm:grid-cols-2">
          <div v-for="item in featureOptions" :key="item.key" class="flex flex-col gap-1">
            <Switch v-model="features[item.key]" :label="__(item.label)" :disabled="busy" />
            <p class="text-xs text-ink-gray-5">{{ __(item.hint) }}</p>
          </div>
        </div>
        <div class="flex flex-wrap gap-2" data-tour="calling-activate">
          <Button variant="solid" :label="__('Save calling settings')" :loading="saving" :disabled="busy && !saving" @click="save" />
          <Button icon-left="lucide-refresh-cw" :label="__('Run readiness checks')" :loading="checking" :disabled="busy && !checking" @click="check" />
          <Button variant="ghost" icon-left="lucide-workflow" :label="__('Open Flow Builder')" @click="openFlows" />
        </div>
        <p v-if="notice" role="status" class="text-sm text-ink-green-3">{{ notice }}</p>
      </div>
      <div class="rounded-6 border border-outline-gray-2 p-4 flex flex-col gap-3">
        <div class="flex justify-between items-center gap-2">
          <h4 class="font-medium">{{ __('Workline capacity') }}</h4>
          <Button size="sm" variant="subtle" icon-left="lucide-refresh-cw" :loading="capacityLoading" :label="__('Check capacity')" @click="loadCapacity" />
        </div>
        <ErrorMessage :message="capacityError"/>
        <template v-if="capacity">
          <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <div class="rounded-4 border border-outline-gray-1 p-2"><p class="text-xs text-ink-gray-5">{{ __('Incoming active') }}</p><p class="text-xl font-medium tabular-nums">{{ capacity.account.incoming }}</p></div>
            <div class="rounded-4 border border-outline-gray-1 p-2"><p class="text-xs text-ink-gray-5">{{ __('Outgoing active') }}</p><p class="text-xl font-medium tabular-nums">{{ capacity.account.outgoing }}</p></div>
            <div class="rounded-4 border border-outline-gray-1 p-2"><p class="text-xs text-ink-gray-5">{{ __('Media sessions') }}</p><p class="text-xl font-medium tabular-nums">{{ capacity.media.available ? capacity.media.used + ' / ' + capacity.media.limit : '—' }}</p></div>
            <div class="rounded-4 border border-outline-gray-1 p-2"><p class="text-xs text-ink-gray-5">{{ __('IVR workers') }}</p><p class="text-xl font-medium tabular-nums">{{ capacity.queues.ivr?.workers ?? '—' }}</p></div>
          </div>
          <p class="text-xs text-ink-gray-5">{{ __('Media capacity is site-wide, not a Meta account limit. Active counts are for this account. This snapshot does not reserve a session or place a call.') }}</p>
          <p v-if="capacity.media.available && capacity.media.remaining===0" class="text-sm text-ink-red-6">{{ __('Local media capacity is exhausted.') }}</p>
          <p class="text-xs">{{ __('Preparation workers') }}: {{ capacity.queues.prepare?.workers ?? '—' }} · {{ __('Pending IVR jobs') }}: {{ capacity.queues.ivr?.pending ?? '—' }}</p>
        </template>
        <p v-else class="text-sm text-ink-gray-5">{{ __('Check the native media service and processing queues without calling customers.') }}</p>
      </div>
      <div class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4" data-tour="calling-meta">
        <h4 class="font-medium text-ink-gray-9">{{ __('Meta calling setup') }}</h4>
        <div v-for="item in metaSteps" :key="item.label" class="flex flex-wrap items-start justify-between gap-2">
          <div class="min-w-0 flex-1">
            <p class="font-medium text-ink-gray-9">{{ __(item.label) }}</p>
            <p class="text-sm text-ink-gray-6">{{ __(item.detail) }}</p>
          </div>
          <a :href="item.url" target="_blank" rel="noopener noreferrer" class="text-sm underline underline-offset-2 text-ink-gray-7">{{ __('Open Meta') }} <span class="lucide-external-link" aria-hidden="true" /></a>
        </div>
        <Button variant="subtle" :label="__('Open account Setup for IDs, token and app secret')" @click="emit('open-setup')" />
        <p class="text-xs text-ink-gray-5">{{ __('Reuse the existing WhatsApp account credentials and callback. Keep the messages subscription; add calls. Never paste your access token or app secret into a flow.') }}</p>
      </div>
      <div>
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h4 class="font-medium text-ink-gray-9">{{ __('Calling readiness') }}</h4>
          <Badge :theme="ready ? 'green' : 'amber'" :label="ready ? __('Checks passed') : __('Needs verification')" />
        </div>
        <div class="divide-y divide-outline-gray-1 rounded-6 border border-outline-gray-2" data-tour="calling-readiness">
          <div v-for="item in checks" :key="item.key" class="flex items-start gap-3 p-3">
            <span class="mt-0.5 size-4 shrink-0" :class="icons[item.state]" aria-hidden="true" />
            <div class="min-w-0 flex-1">
              <p class="font-medium text-ink-gray-9">{{ __(item.label) }}</p>
              <p class="break-words text-sm text-ink-gray-6">{{ __(item.detail) }}</p>
            </div>
            <Badge :theme="themes[item.state]" :label="__(labels[item.state])" />
          </div>
        </div>
        <div class="mt-4 flex flex-wrap items-center justify-between gap-2 rounded-6 border border-outline-gray-2 p-3">
          <div class="min-w-0">
            <p class="font-medium text-ink-gray-9">{{ __('Browser microphone and WebRTC') }}</p>
            <p class="text-sm text-ink-gray-6">{{ browserResult || __('Test this browser before answering. No call is placed.') }}</p>
          </div>
          <Button icon-left="lucide-mic" :label="__('Test microphone')" :loading="testingMic" @click="testMic" />
        </div>
        <p class="mt-3 text-sm text-ink-gray-6">{{ __('Readiness checks do not place a call, send a message or prove browser audio works. After enabling, make a test call from an existing WhatsApp contact and check the call history.') }}</p>
      </div>
    </template>
  </div>
</template>
<script setup>
import { computed, onMounted, ref, watch } from 'vue'
import { Badge, Button, ErrorMessage, Switch, call } from 'frappe-ui'
import { useRouter } from 'vue-router'
import { session } from '@/data/session'
import { useUI } from '@/stores/ui'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ account: {type:String,required:true}, appId: {type:[String,Number],default:''} })
const emit=defineEmits(['open-setup'])
const metaSteps=computed(()=>{
  const id=String(props.appId||'')
  const app=/^[0-9]+$/.test(id)?'https://developers.facebook.com/apps/'+id+'/':'https://developers.facebook.com/apps/'
  return [
    {label:'Phone number calling',detail:'In WhatsApp Manager → Account tools → Phone numbers, open the number settings and Calls tab. Enable calling if available.',url:'https://business.facebook.com/wa/manage/phone-numbers/'},
    {label:'Calls webhook field',detail:'Open your Meta app → WhatsApp → Configuration → Webhook fields. Subscribe to calls in addition to messages; keep the existing callback.',url:app},
    {label:'Meta app ID and secret',detail:'App settings → Basic. Copy the app ID and app secret into OneChat account Setup only if missing.',url:/^[0-9]+$/.test(id)?app+'settings/basic/':app},
    {label:'Phone number ID, business account ID and access token',detail:'Open WhatsApp → API setup. Reuse the connected number and authorized business token. Save missing values in account Setup.',url:app},
  ]
})
const router=useRouter(), ui=useUI()
const enabled=ref(false), savedEnabled=ref(false), flow=ref(''), checks=ref([])
const browserResult=ref(''), testingMic=ref(false)
async function testMic(){
  testingMic.value=true
  let stream
  try{
    if (!window.isSecureContext || !window.RTCPeerConnection || !navigator.mediaDevices?.getUserMedia) {
      browserResult.value=__('This browser needs HTTPS, microphone permission and WebRTC support.')
      return
    }
    stream=await navigator.mediaDevices.getUserMedia({audio:true})
    browserResult.value=stream.getAudioTracks().some(track=>track.readyState==='live')?__('Microphone permission and WebRTC available. Remote audio has not been tested.'):__('No active microphone track.')
  }catch(e){browserResult.value=__('Microphone access failed. Check browser permissions and audio device.')}
  finally{stream?.getTracks().forEach(track=>track.stop());testingMic.value=false}
}
const loading=ref(true), saving=ref(false), checking=ref(false), ready=ref(false), error=ref(''), notice=ref('')
const features=ref({})
const capacity=ref(null),capacityLoading=ref(false),capacityError=ref('')
let capacityGeneration=0
watch(()=>props.account,()=>{capacityGeneration++;capacity.value=null;capacityLoading.value=false;capacityError.value=''})
async function loadCapacity(){
 const current=++capacityGeneration,account=props.account
 capacityLoading.value=true;capacityError.value=''
 try{const row=await call('onechat.calling.capacity.snapshot',{account});if(current===capacityGeneration&&account===props.account)capacity.value=row}
 catch{if(current===capacityGeneration){capacity.value=null;capacityError.value=__('Unable to read workline capacity.')}}
 finally{if(current===capacityGeneration)capacityLoading.value=false}
}
const featureOptions=[
  {key:'voice_rotation',label:'Rotate team offers',hint:'Ring available team members in timed order.'},
  {key:'voice_reservation',label:'Exclusive answer reservation',hint:'Prevent two tabs from answering the same call.'},
  {key:'voice_cta',label:'Call invitation buttons',hint:'Allow customer-initiated WhatsApp call buttons.'},
  {key:'voice_outbound',label:'Native outbound calling (pilot)',hint:'Enable only after direct Meta and separate-device media qualification. Requires customer permission and outbound-capable media service.'},
  {key:'voice_multi_call',label:'Hold and answer a second incoming call (pilot)',hint:'Two incoming calls to the same workline in the same browser. Requires a new device-bound call and a direct personal offer. Internal and outbound switching are not included.'},
  {key:'voice_mixed_call',label:'Mixed incoming and outgoing calls (pilot)',hint:'Hold either direction and start or answer the other call on the same workline and browser. Requires native outbound calling and a different customer. Incoming waiting offers must target you directly.'},
  {key:'voice_correlation',label:'Track invitation journeys',hint:'Match provider-echoed invitation identifiers.'},
  {key:'voice_invitation_route',label:'Invitation-specific IVR',hint:'Requires invitations and journey tracking.'},
  {key:'voice_chat_handoff',label:'Continue in chat',hint:'Consent-based follow-up within an open message window.'},
]
const busy=computed(()=>loading.value||saving.value||checking.value)
const icons={ok:'lucide-circle-check text-ink-green-3',blocked:'lucide-circle-x text-ink-red-3',warning:'lucide-triangle-alert text-ink-amber-3',unchecked:'lucide-circle-help text-ink-gray-5'}
const themes={ok:'green',blocked:'red',warning:'amber',unchecked:'gray'}
const labels={ok:'Passed',blocked:'Blocked',warning:'Review',unchecked:'Not checked'}
async function load(){
  loading.value=true; error.value=''
  try{
    const r=await call('onechat.calling.settings.get_settings',{account:props.account})
    enabled.value=savedEnabled.value=r.enabled; flow.value=r.flow; features.value=r.features||{}; checks.value=r.checks; ready.value=r.ready
  }catch(e){error.value=errorMessage(e)}finally{loading.value=false}
}
async function check(){
  checking.value=true; error.value=''; notice.value=''
  try{const r=await call('onechat.calling.settings.check',{account:props.account});checks.value=r.checks;ready.value=r.ready;flow.value=r.flow||''}
  catch(e){error.value=errorMessage(e)}finally{checking.value=false}
}
async function save(){
  saving.value=true;error.value='';notice.value=''
  try{
    const r=await call('onechat.calling.settings.save',{account:props.account,enabled:enabled.value?1:0,features:JSON.stringify(features.value)})
    savedEnabled.value=enabled.value=r.enabled
    session.user={...session.user,...await call('onechat.workspace.session.me')}
    await check()
    notice.value=__('Calling settings saved.')
  }catch(e){const message=errorMessage(e);await check();error.value=message}finally{saving.value=false}
}
function openFlows(){ui.settingsDialog=false;router.push({name:'Flows'})}
onMounted(load)
</script>
