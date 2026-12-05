<template>
  <SettingsHeader :title="__('Communication policy')" :description="__('Global agent device and WhatsApp synchronization preferences')"/>
  <SettingsBody>
    <div v-if="loading" class="pt-6 text-sm text-ink-gray-5">{{ __('Loading policy…') }}</div>
    <div v-else-if="policy" class="space-y-5 pt-5">
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-4">
        <div class="flex items-start justify-between gap-2"><div><h3 class="font-semibold">{{ __('Agent call handoff') }}</h3><p class="text-sm text-ink-gray-6">{{ __('Choose the future default for eligible agents.') }}</p></div><Badge theme="gray" :label="__('Not active')"/></div>
        <Switch v-model="policy.handoff_requested" :label="__('Request mobile call handoff')" :disabled="busy"/>
        <FormControl v-model="policy.default_mode" type="select" :options="modes" :label="__('Default ringing preference')" :disabled="busy"/>
        <Switch v-model="policy.allow_override" :label="__('Allow agents to override the default')" :disabled="busy"/>
        <Switch v-model="policy.allow_manual" :label="__('Allow agents to switch devices during calls')" :disabled="busy"/>
        <FormControl v-model="policy.fallback_seconds" type="number" :label="__('System-first fallback delay (5–30 seconds)')" :disabled="busy"/>
        <Switch v-model="policy.allow_system_fallback" :label="__('Allow system fallback if WhatsApp is unavailable')" :disabled="busy"/>
        <p class="text-xs text-ink-gray-5">{{ __('Settings are saved for future activation. Outbound calling permission, media bridging and device acceptance are not ready; existing system and customer calls remain unchanged.') }}</p>
      </div>
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-3">
        <div class="flex items-start justify-between gap-2"><div><h3 class="font-semibold">{{ __('WhatsApp message synchronization') }}</h3><p class="text-sm text-ink-gray-6">{{ __('Select accounts and a maximum number of daily delivery attempts per account.') }}</p></div><Badge theme="gray" :label="__('Not active')"/></div>
        <Switch v-model="policy.mirror_requested" :label="__('Request a controlled synchronization pilot')" :disabled="busy"/>
        <label v-for="a in accounts" :key="a" class="flex items-center gap-2 text-sm"><input type="checkbox" :checked="policy.mirror_accounts.includes(a)" :disabled="busy" @change="toggle(a)"/>{{ a }}</label>
        <FormControl v-model="policy.daily_limit" type="number" :label="__('Daily attempt limit (1–10,000)')" :disabled="busy"/>
        <p class="text-xs text-ink-gray-5">{{ __('This is a request, not a live activation switch. Both agents still need verified numbers and conversation consent. No historical messages are exported.') }}</p>
      </div>
      <div class="rounded-lg border border-outline-gray-2 p-4 space-y-3">
        <div class="flex items-center justify-between gap-2"><h3 class="font-semibold">{{ __('Delivery diagnostics') }}</h3><Button variant="subtle" :label="__('Refresh')" :disabled="busy" @click="diagnostics"/></div>
        <div v-for="r in health" :key="r.account" class="space-y-2 rounded-md bg-surface-gray-2 p-3">
          <p class="font-medium text-sm">{{ r.account }}</p>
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
import {ref,onMounted,onBeforeUnmount} from 'vue'
import {SettingsHeader,SettingsBody,Badge,Switch,FormControl,Button,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const API='onechat.collaboration.communication_policy.'
const policy=ref(null),revision=ref(0),accounts=ref([]),loading=ref(true),busy=ref(false),error=ref(''),notice=ref(''),health=ref([])
const modes=[['system_only','OneChat only'],['whatsapp_only','WhatsApp only'],['parallel','Ring both'],['system_first','OneChat first, then WhatsApp']].map(([value,label])=>({value,label:__(label)}))
let alive=true
function apply(r){if(!alive)return;policy.value=r.policy;revision.value=r.revision;accounts.value=r.accounts||[]}
async function load(){if(busy.value)return;loading.value=true;error.value='';notice.value='';try{apply(await call(API+'get'));await diagnostics()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)loading.value=false}}
function toggle(a){const set=new Set(policy.value.mirror_accounts);set.has(a)?set.delete(a):set.add(a);policy.value.mirror_accounts=[...set]}
async function save(){if(busy.value||!policy.value)return;busy.value=true;error.value='';notice.value='';try{apply(await call(API+'save',{policy:JSON.stringify({...policy.value,daily_limit:Number(policy.value.daily_limit),fallback_seconds:Number(policy.value.fallback_seconds)}),expected_revision:revision.value}));if(alive)notice.value=__('Policy saved. Live activation remains disabled.')}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
async function diagnostics(){try{const r=await call('onechat.collaboration.mirror_diagnostics.status');if(alive)health.value=r.rows||[]}catch(e){if(alive)error.value=errorMessage(e)}}
async function recover(account){if(busy.value)return;busy.value=true;error.value='';try{const r=await call('onechat.collaboration.mirror_diagnostics.recover',{account});if(alive)notice.value=__('Recovered {0} abandoned attempts.').format(r.recovered);await diagnostics()}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
onMounted(load)
onBeforeUnmount(()=>{alive=false})
</script>
