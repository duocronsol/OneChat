<template>
  <SettingsHeader :title="__('Communication policy')" :description="__('Global agent device and WhatsApp synchronization preferences')"/>
  <SettingsBody>
    <div v-if="loading" class="pt-6 text-sm text-ink-gray-5">{{ __('Loading policy…') }}</div>
    <div v-else-if="policy" class="space-y-5 pt-5">
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-4">
        <div class="flex items-start justify-between gap-2"><div><h3 class="font-semibold">{{ __('Agent call handoff') }}</h3><p class="text-sm text-ink-gray-6">{{ __('Choose the default for qualified agents.') }}</p></div><Badge :theme="mobileHealth?.bridge_ready?'green':'gray'" :label="mobileHealth?.bridge_ready?__('Bridge ready'):__('Check readiness')"/></div>
        <Switch v-model="policy.handoff_requested" :label="__('Request mobile call handoff')" :disabled="busy"/>
        <FormControl v-model="policy.default_mode" type="select" :options="modes" :label="__('Default ringing preference')" :disabled="busy"/>
        <Switch v-model="policy.allow_override" :label="__('Allow agents to override the default')" :disabled="busy"/>
        <Switch v-model="policy.allow_manual" :label="__('Allow agents to switch devices during calls')" :disabled="busy"/>
        <FormControl v-model="policy.fallback_seconds" type="number" :label="__('System-first fallback delay (5–30 seconds)')" :disabled="busy"/>
        <Switch v-model="policy.allow_system_fallback" :label="__('Allow system fallback if WhatsApp is unavailable')" :disabled="busy"/>
        <p class="text-xs text-ink-gray-5">{{ __('Routing requires account qualification, live local readiness and current endpoint permission. Agents can check their own permission from Profile. The operation checks below do not place calls.') }}</p>
        <div v-if="accounts.length" class="rounded-md bg-surface-gray-2 p-3 space-y-2">
          <p class="text-sm font-medium">{{ __('Mobile endpoint readiness') }}</p>
          <FormControl type="select" :label="__('Business account')" :options="accounts.map(a=>({label:a,value:a}))" v-model="mobileAccount"/>
          <Button size="sm" variant="subtle" :label="__('Check readiness and operations')" :loading="mobileBusy" :disabled="!mobileAccount || mobileBusy" @click="mobileSummary"/>
          <div v-if="mobileHealth" class="grid grid-cols-2 gap-2 text-xs">
            <div>{{ __('Registrations') }}: <b>{{ mobileHealth.counts.registered }}</b></div>
            <div>{{ __('Verified, opted in and eligible') }}: <b>{{ mobileHealth.counts.verified_opted_in }}</b></div>
            <div>{{ __('Recent permission checks') }}: <b>{{ mobileHealth.counts.permission_observed }}</b></div>
            <div>{{ __('Recent permitted endpoints') }}: <b>{{ mobileHealth.counts.permission_allowed }}</b></div>
            <div>{{ __('Bridge readiness') }}: <b>{{ mobileHealth.bridge_ready?__('Ready'):__('Not ready') }}</b></div>
          </div>
          <div v-if="mobileOps" class="border-t border-outline-gray-2 pt-2 space-y-1 text-xs">
            <p class="font-medium">{{ __('Calling operations') }}</p>
            <p>{{ __('Runtime gate') }}: {{ mobileOps.runtime_configured ? __('Configured') : __('Off') }} · {{ __('Account gate') }}: {{ mobileOps.account_gate_configured ? __('Configured') : __('Off') }}</p>
            <p>{{ __('WhatsApp-only gate') }}: {{ mobileOps.whatsapp_only_gate ? __('Configured') : __('Off') }} · {{ __('Media capability') }}: {{ mobileOps.media_capability ? __('Reported ready') : __('Not confirmed') }}</p>
            <p>{{ __('Arbitration workers') }}: {{ mobileOps.workers.arbitration ?? __('Unavailable') }} · {{ __('Dispatch workers') }}: {{ mobileOps.workers.dispatch ?? __('Unavailable') }}</p>
            <p>{{ __('Races') }}: {{ Object.entries(mobileOps.race_counts).map(([state,count])=>__(state)+': '+count).join(' · ') || __('None') }}</p>
            <p>{{ __('Provider legs') }}: {{ Object.entries(mobileOps.leg_counts).map(([state,count])=>__(state)+': '+count).join(' · ') || __('None') }}</p>
            <p>{{ __('Unresolved cleanup') }}: <b>{{ mobileOps.unresolved }}</b></p>
            <p class="text-ink-gray-5">{{ __('Historical ledger totals and local capabilities; not proof of live handset acceptance. No personal numbers or call IDs are shown.') }}</p>
          </div>
          <p v-if="mobileHealth?.truncated" class="text-xs">{{ __('Showing the first 100 registrations only.') }}</p>
          <p class="text-xs text-ink-gray-5">{{ __('Counts reflect recent agent checks, not guaranteed permission or actual routing. Personal numbers and identities are not displayed.') }}</p>
        </div>
      </div>
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-3">
        <div class="flex items-start justify-between gap-2"><div><h3 class="font-semibold">{{ __('WhatsApp message synchronization') }}</h3><p class="text-sm text-ink-gray-6">{{ __('Select accounts and a maximum number of daily delivery attempts per account.') }}</p></div><Badge :theme="health.some(r=>r.runtime_enabled)?'green':'gray'" :label="health.some(r=>r.runtime_enabled)?__('Delivery active'):__('Not active')"/></div>
        <Switch v-model="policy.mirror_requested" :label="__('Request a controlled synchronization pilot')" :disabled="busy"/>
        <label v-for="a in accounts" :key="a" class="flex items-center gap-2 text-sm"><input type="checkbox" :checked="policy.mirror_accounts.includes(a)" :disabled="busy" @change="toggle(a)"/>{{ a }}</label>
        <FormControl v-model="policy.daily_limit" type="number" :label="__('Daily attempt limit (1–10,000)')" :disabled="busy"/>
        <p class="text-xs text-ink-gray-5">{{ __('A separate approved account release must match this policy revision. Policy changes suspend delivery until requalified. Both agents need fresh consent and verified numbers. No historical messages are exported.') }}</p>
      </div>
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-3">
        <div class="flex items-center justify-between gap-2"><h3 class="font-semibold">{{ __('Delivery diagnostics') }}</h3><Button variant="subtle" :label="__('Refresh')" :disabled="busy" @click="diagnostics"/></div>
        <div v-for="r in health" :key="r.account" class="space-y-2 rounded-md bg-surface-gray-2 p-3">
          <div class="flex flex-wrap items-center justify-between gap-2"><p class="font-medium text-sm">{{ r.account }}</p><Badge :theme="r.blockers?.length?'orange':'gray'" :label="r.blockers?.length?__('Delivery blocked'):__('Check readiness')"/></div>
          <div class="grid gap-1 text-xs sm:grid-cols-2">
            <p>{{ __('Policy requested') }}: <b>{{ r.requested?__('Yes'):__('No') }}</b></p>
            <p>{{ __('Provider approval configured') }}: <b>{{ r.approval_configured?__('Yes'):__('No') }}</b></p>
            <p>{{ __('Delivery runtime') }}: <b>{{ r.runtime_enabled?__('Enabled'):__('Closed') }}</b></p>
          </div>
          <p v-if="r.activation_at" class="text-xs text-ink-gray-6">{{ __('Delivery boundary') }}: {{ r.activation_at }}</p>
          <p v-if="r.blockers?.length" class="text-xs text-ink-amber-4">{{ r.blockers.map(b=>__(mirrorBlockers[b]||'Delivery blocked')).join(' · ') }}</p>
          <p class="text-xs text-ink-gray-6">{{ __('Daily reserved attempts') }}: {{ r.reserved }} / {{ r.daily_limit }}</p>
          <p class="text-xs text-ink-gray-6">{{ Object.entries(r.counts).map(([state,count])=>__(state)+': '+count).join(' · ') || __('No delivery records') }}</p>
          <Button v-if="r.counts.Sending" variant="subtle" :label="__('Mark abandoned attempts unconfirmed')" :disabled="busy" @click="recover(r.account)"/>
        </div>
        <p class="text-xs text-ink-gray-5">{{ __('Recovery never resends a message. Only claims older than ten minutes can be marked unconfirmed.') }}</p>
      </div>
      <div class="flex gap-2"><Button variant="solid" :loading="busy" :disabled="busy" :label="__('Save policy')" @click="save"/><Button variant="subtle" :disabled="busy" :label="__('Reload')" @click="load"/></div>
      <p v-if="notice" role="status" class="text-sm text-ink-green-3">{{ notice }}</p>
    </div>
    <ErrorMessage :message="error"/>
  </SettingsBody>
</template>
<script setup>
import {ref,watch,onMounted,onBeforeUnmount} from 'vue'
import {SettingsHeader,SettingsBody,Badge,Switch,FormControl,Button,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const API='onechat.collaboration.communication_policy.'
const policy=ref(null),revision=ref(0),accounts=ref([]),loading=ref(true),busy=ref(false),error=ref(''),notice=ref(''),health=ref([])
const mirrorBlockers={policy_not_requested:'Account not requested in policy',provider_approval_not_configured:'Provider approval not configured',delivery_release_closed:'Delivery release not active'}
const modes=[['system_only','OneChat only'],['whatsapp_only','WhatsApp only'],['parallel','Ring both'],['system_first','OneChat first, then WhatsApp']].map(([value,label])=>({value,label:__(label)}))
let alive=true,mobileGeneration=0
const mobileAccount=ref(''),mobileHealth=ref(null),mobileOps=ref(null),mobileBusy=ref(false)
watch(mobileAccount,()=>{mobileGeneration++;mobileHealth.value=null;mobileOps.value=null;mobileBusy.value=false})
async function mobileSummary(){
 if(mobileBusy.value||!mobileAccount.value)return
 const selected=mobileAccount.value,epoch=++mobileGeneration
 mobileBusy.value=true;mobileHealth.value=null;mobileOps.value=null
 try{const [r,o]=await Promise.all([call('onechat.calling.mobile_readiness.admin_summary',{account:selected}),call('onechat.calling.mobile_operations.summary',{account:selected})]);if(alive&&epoch===mobileGeneration){mobileHealth.value=r;mobileOps.value=o}}
 catch(e){if(alive&&epoch===mobileGeneration)error.value=errorMessage(e)}
 finally{if(alive&&epoch===mobileGeneration)mobileBusy.value=false}
}

function apply(r){if(!alive)return;policy.value=r.policy;revision.value=r.revision;accounts.value=r.accounts||[];if(!accounts.value.includes(mobileAccount.value))mobileAccount.value=accounts.value[0]||''}
async function load(){if(busy.value)return;loading.value=true;error.value='';notice.value='';try{apply(await call(API+'get'));await diagnostics()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)loading.value=false}}
function toggle(a){const set=new Set(policy.value.mirror_accounts);set.has(a)?set.delete(a):set.add(a);policy.value.mirror_accounts=[...set]}
async function save(){if(busy.value||!policy.value)return;busy.value=true;error.value='';notice.value='';try{apply(await call(API+'save',{policy:JSON.stringify({...policy.value,daily_limit:Number(policy.value.daily_limit),fallback_seconds:Number(policy.value.fallback_seconds)}),expected_revision:revision.value}));if(alive)notice.value=__('Policy saved. Routing still depends on account and endpoint readiness.');await diagnostics()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
async function diagnostics(){try{const r=await call('onechat.collaboration.mirror_diagnostics.status');if(alive)health.value=r.rows||[]}catch(e){if(alive)error.value=errorMessage(e)}}
async function recover(account){if(busy.value)return;busy.value=true;error.value='';try{const r=await call('onechat.collaboration.mirror_diagnostics.recover',{account});if(alive)notice.value=__('Recovered {0} abandoned attempts.').format(r.recovered);await diagnostics()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
onMounted(load)
onBeforeUnmount(()=>{alive=false})
</script>
