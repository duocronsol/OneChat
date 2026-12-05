<template>
  <section class="rounded-lg border border-outline-gray-2 bg-surface-base p-4">
    <div class="flex flex-wrap items-start justify-between gap-3">
      <div>
        <h4 class="font-semibold text-ink-gray-9">{{ __('Agent-to-agent calling') }}</h4>
        <p class="mt-1 text-sm text-ink-gray-6">{{ result ? __(readinessLabel(result.reason)) : __('Check internal calling availability independently of WhatsApp.') }}</p>
      </div>
      <Badge :theme="result?.enabled?'green':'gray'" :label="result?.enabled?__('Available'):__('Not ready')" />
    </div>
    <p v-if="result?.checks" class="mt-2 text-xs text-ink-gray-6">{{ __(sourceLabels[result.relay_source]||'Relay source unavailable') }}</p>
    <div v-if="result?.checks" class="mt-3 divide-y divide-outline-gray-1">
      <div v-for="check in rows" :key="check.key" class="flex items-center justify-between gap-3 py-2 text-sm">
        <span>{{ __(check.label) }}</span>
        <Badge :theme="check.ok?'green':'amber'" :label="check.ok?__('Passed'):__('Needs attention')"/>
      </div>
    </div>
    <ErrorMessage :message="error"/>
    <div class="mt-3 flex flex-wrap gap-2">
      <Button variant="subtle" icon-left="lucide-refresh-cw" :label="__('Check availability')" :loading="busy" @click="load"/>
      <Button v-if="result?.checks" variant="subtle" icon-left="lucide-network" :label="__('Test media relay')" :loading="testing" :disabled="!result.checks.relay_configured||result.checks.emergency_stop" @click="runProbe"/>
    </div>
    <p v-if="probe!=='untested'" class="mt-2 text-sm" role="status">{{ __(probeLabels[probe]||'Test failed') }}</p>
    <p class="mt-3 text-xs text-ink-gray-5">{{ __('A relay allocation test uses no microphone or call. A successful result does not prove two-way audio. Complete a real test call between two agents before rollout.') }}</p>
  </section>
</template>
<script setup>
import {computed,ref,onMounted,onBeforeUnmount} from 'vue'
import {Badge,Button,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {readinessLabel} from '@/utils/internalCallReadiness'
import {testRelay} from '@/utils/relayProbe'
const result=ref(null),busy=ref(false),testing=ref(false),error=ref(''),probe=ref('untested')
const labels={collaboration:'Internal collaboration',session_schema:'Call-session database',relay_configured:'Authenticated TURN configuration',activation:'Internal call activation',emergency_stop:'Emergency stop off',registered:'Enabled agent account',extension:'Assigned extension'}
const sourceLabels={host:'Using shared host STUN/TURN service',site:'Using explicitly configured site TURN service',site_incomplete:'Explicit site TURN configuration is incomplete',missing:'Host relay provisioning is required'}
const probeLabels={allocated:'Relay candidate obtained from this browser.',relay_missing:'Media relay not configured.',paused:'Calling is paused.',unsupported:'Secure WebRTC browser required.',no_relay:'No relay candidate received.',failed:'Relay allocation failed. Check configuration, firewall and network.',cancelled:'Test cancelled.'}
const rows=computed(()=>Object.entries(result.value?.checks||{}).filter(([key])=>labels[key]).map(([key,value])=>({key,label:labels[key],ok:key==='emergency_stop'?!value:!!value})))
let generation=0,controller,alive=true
async function load(){
  if(busy.value)return
  const g=++generation;busy.value=true;error.value=''
  try{const r=await call('onechat.calling.internal_readiness.status');if(alive&&g===generation)result.value=r}
  catch{if(alive&&g===generation){result.value=null;error.value=__('Could not check internal calling readiness.')}}
  finally{if(alive&&g===generation)busy.value=false}
}
async function runProbe(){
  if(testing.value||!result.value?.checks?.relay_configured)return
  testing.value=true;probe.value='untested';controller=new AbortController()
  try{const outcome=await testRelay(()=>call('onechat.calling.internal_readiness.relay_probe'),controller.signal);if(alive)probe.value=outcome}
  finally{if(alive)testing.value=false;controller=null}
}
onMounted(load)
onBeforeUnmount(()=>{alive=false;++generation;controller?.abort()})
</script>
