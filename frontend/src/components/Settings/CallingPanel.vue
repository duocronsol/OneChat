<template>
  <div class="flex flex-col gap-5 pt-5">
    <div class="flex flex-wrap items-center justify-between gap-3">
      <div>
        <h3 class="text-lg font-semibold text-ink-gray-9">{{ __('WhatsApp calling') }}</h3>
        <p class="text-sm text-ink-gray-6">{{ __('Choose the published native flow that handles incoming calls to this number.') }}</p>
      </div>
      <Badge :theme="savedEnabled ? 'green' : 'gray'" :label="savedEnabled ? __('Enabled') : __('Disabled')" />
    </div>
    <ErrorMessage :message="error" />
    <div v-if="loading" class="text-sm text-ink-gray-5">{{ __('Loading calling settings…') }}</div>
    <template v-else>
      <div class="flex flex-col gap-4 rounded-6 border border-outline-gray-2 p-4">
        <FormControl v-model="flow" type="select" :label="__('Incoming call flow')" :options="options" :disabled="busy" />
        <p v-if="!choices.length" class="text-sm text-ink-gray-6">{{ __('Publish an incoming WhatsApp call flow in Automation → Flows first.') }}</p>
        <Switch v-model="enabled" :label="__('Enable incoming calls')" :disabled="busy" />
        <p class="text-sm text-ink-gray-6">{{ __('Saving an enabled account requires a successful live readiness check. Disabling does not change your messaging connection.') }}</p>
        <div class="grid gap-3 border-t border-outline-gray-1 pt-3 sm:grid-cols-2">
          <div v-for="item in featureOptions" :key="item.key" class="flex flex-col gap-1">
            <Switch v-model="features[item.key]" :label="__(item.label)" :disabled="busy" />
            <p class="text-xs text-ink-gray-5">{{ __(item.hint) }}</p>
          </div>
        </div>
        <div class="flex flex-wrap gap-2">
          <Button variant="solid" :label="__('Save calling settings')" :loading="saving" :disabled="busy && !saving" @click="save" />
          <Button icon-left="lucide-refresh-cw" :label="__('Run readiness checks')" :loading="checking" :disabled="busy && !checking" @click="check" />
          <Button variant="ghost" icon-left="lucide-workflow" :label="__('Open Flow Builder')" @click="openFlows" />
        </div>
        <p v-if="notice" role="status" class="text-sm text-ink-green-3">{{ notice }}</p>
      </div>
      <div>
        <div class="mb-2 flex flex-wrap items-center justify-between gap-2">
          <h4 class="font-medium text-ink-gray-9">{{ __('Calling readiness') }}</h4>
          <Badge :theme="ready ? 'green' : 'amber'" :label="ready ? __('Checks passed') : __('Needs verification')" />
        </div>
        <div class="divide-y divide-outline-gray-1 rounded-6 border border-outline-gray-2">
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
import { Badge, Button, ErrorMessage, FormControl, Switch, call } from 'frappe-ui'
import { useRouter } from 'vue-router'
import { session } from '@/data/session'
import { useUI } from '@/stores/ui'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ account: {type:String,required:true} })
const router=useRouter(), ui=useUI()
const enabled=ref(false), savedEnabled=ref(false), flow=ref(''), choices=ref([]), checks=ref([])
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
const featureOptions=[
  {key:'voice_rotation',label:'Rotate team offers',hint:'Ring available team members in timed order.'},
  {key:'voice_reservation',label:'Exclusive answer reservation',hint:'Prevent two tabs from answering the same call.'},
  {key:'voice_cta',label:'Call invitation buttons',hint:'Allow customer-initiated WhatsApp call buttons.'},
  {key:'voice_correlation',label:'Track invitation journeys',hint:'Match provider-echoed invitation identifiers.'},
  {key:'voice_invitation_route',label:'Invitation-specific IVR',hint:'Requires invitations and journey tracking.'},
  {key:'voice_chat_handoff',label:'Continue in chat',hint:'Consent-based follow-up within an open message window.'},
]
const busy=computed(()=>loading.value||saving.value||checking.value)
const options=computed(()=>[{label:__('Select a published flow'),value:''},...choices.value.map(r=>({label:r.label+' · v'+r.version,value:r.name})),...(flow.value&&!choices.value.some(r=>r.name===flow.value)?[{label:flow.value+' · '+__('Unavailable'),value:flow.value}]:[])])
const icons={ok:'lucide-circle-check text-ink-green-3',blocked:'lucide-circle-x text-ink-red-3',warning:'lucide-triangle-alert text-ink-amber-3',unchecked:'lucide-circle-help text-ink-gray-5'}
const themes={ok:'green',blocked:'red',warning:'amber',unchecked:'gray'}
const labels={ok:'Passed',blocked:'Blocked',warning:'Review',unchecked:'Not checked'}
async function load(){
  loading.value=true; error.value=''
  try{
    const r=await call('onechat.calling.settings.get_settings',{account:props.account})
    enabled.value=savedEnabled.value=r.enabled; flow.value=r.flow; choices.value=r.options; features.value=r.features||{}; checks.value=r.checks; ready.value=r.ready
  }catch(e){error.value=errorMessage(e)}finally{loading.value=false}
}
async function check(){
  checking.value=true; error.value=''; notice.value=''
  try{const r=await call('onechat.calling.settings.check',{account:props.account,flow:flow.value||null});checks.value=r.checks;ready.value=r.ready}
  catch(e){error.value=errorMessage(e)}finally{checking.value=false}
}
async function save(){
  saving.value=true;error.value='';notice.value=''
  try{
    const r=await call('onechat.calling.settings.save',{account:props.account,flow:flow.value||null,enabled:enabled.value?1:0,features:JSON.stringify(features.value)})
    savedEnabled.value=enabled.value=r.enabled
    session.user={...session.user,...await call('onechat.workspace.session.me')}
    await check()
    notice.value=__('Calling settings saved.')
  }catch(e){const message=errorMessage(e);await check();error.value=message}finally{saving.value=false}
}
function openFlows(){ui.settingsDialog=false;router.push({name:'Flows'})}
watch(flow,()=>{ready.value=false})
onMounted(load)
</script>
