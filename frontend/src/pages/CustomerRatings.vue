<template>
  <AppHeader>
    <template #actions><Button icon-left="lucide-refresh-cw" variant="ghost" :label="__('Refresh')" :loading="loading" @click="load(false)" /></template>
  </AppHeader>
  <div class="mx-auto w-full max-w-[1400px] space-y-4 px-3 py-5 sm:px-5">
    <form class="grid gap-3 rounded-lg border border-outline-gray-2 bg-surface-white p-3 sm:grid-cols-2 lg:grid-cols-4" @submit.prevent="load(true)">
      <FormControl v-model="customer" :label="__('Customer / conversation')" :placeholder="__('Name, phone or reference')" />
      <FormControl v-model="agent" type="select" :label="__('Assigned agent')" :options="[{label:__('All agents'),value:''},...agents]" />
      <FormControl v-model="score" type="select" :label="__('Rating')" :options="scoreOptions" />
      <FormControl v-model="status" type="select" :label="__('Survey status')" :options="statusOptions" />
      <FormControl v-model="start" type="date" :label="__('Resolved from')" />
      <FormControl v-model="end" type="date" :label="__('Resolved to')" />
      <div class="flex items-end gap-2 sm:col-span-2">
        <Button variant="solid" icon-left="lucide-search" :loading="loading" :label="__('Apply filters')" @click.prevent="load(true)" />
        <Button variant="subtle" :label="__('Clear')" @click.prevent="reset" />
      </div>
    </form>
    <div class="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-5">
      <div v-for="item in cards" :key="item.label" class="rounded-lg border border-outline-gray-2 bg-surface-white p-3">
        <p class="text-xs font-medium text-ink-gray-5">{{ item.label }}</p>
        <div class="mt-1 text-2xl font-semibold tabular-nums" :class="item.color || ''">{{ item.value }}</div>
        <p v-if="item.subtitle" class="mt-1 text-xs text-ink-gray-5">{{ item.subtitle }}</p>
      </div>
    </div>
    <p v-if="error" class="rounded bg-surface-red-1 p-3 text-sm text-ink-red-6" role="alert">{{ error }}</p>
    <div class="overflow-hidden rounded-lg border border-outline-gray-2 bg-surface-white">
      <div class="flex flex-wrap items-center justify-between gap-2 border-b border-outline-gray-2 px-4 py-3">
        <h2 class="font-semibold">{{ __('Customer ratings') }}</h2>
        <span class="text-xs text-ink-gray-5">{{ __('{0} resolved conversations').format(totals.total || 0) }}</span>
      </div>
      <div class="overflow-x-auto">
        <table class="min-w-[900px] table-auto w-full text-left text-sm">
          <thead class="bg-surface-gray-1 text-xs text-ink-gray-5"><tr>
            <th class="px-3 py-2">{{ __('Customer / conversation') }}</th><th class="px-3 py-2">{{ __('Assigned agent') }}</th>
            <th class="px-3 py-2">{{ __('Resolved') }}</th><th class="px-3 py-2">{{ __('Rating') }}</th><th class="px-3 py-2">{{ __('Survey status') }}</th>
            <th class="px-3 py-2">{{ __('Resolution reason') }}</th><th class="px-3 py-2">{{ __('Actions') }}</th>
          </tr></thead>
          <tbody>
            <tr v-for="row in rows" :key="row.name" class="border-t border-outline-gray-1 hover:bg-surface-gray-1">
              <td class="max-w-xs px-3 py-2.5"><div class="font-medium truncate">{{ row.contact_name || row.contact }}</div><div class="text-xs text-ink-gray-5 truncate">{{ row.subject || row.name }} · {{ row.mobile_no || '' }}</div></td>
              <td class="px-3 py-2.5">{{ row.agent_name || row.assigned_to || __('Unassigned') }}</td>
              <td class="px-3 py-2.5 whitespace-nowrap">{{ stamp(row.resolved_at) }}</td>
              <td class="px-3 py-2.5"><Badge v-if="row.csat_score" :theme="ratingTheme(row.csat_score)" :label="ratingLabel(row.csat_score)" /><span v-else class="text-ink-gray-5">—</span></td>
              <td class="px-3 py-2.5"><Badge :theme="surveyTheme(row.survey_status)" :label="__(row.survey_status)" /><div v-if="row.provider_status" class="mt-1 text-xs text-ink-gray-5">{{ __(row.provider_status) }}</div></td>
              <td class="max-w-[220px] truncate px-3 py-2.5">{{ row.resolution_reason || '—' }}</td>
              <td class="px-3 py-2.5"><Button size="sm" variant="subtle" :label="__('Investigate')" @click="selected=row" /></td>
            </tr>
            <tr v-if="!rows.length"><td colspan="7" class="px-4 py-10 text-center text-ink-gray-5">{{ loading ? __('Loading…') : __('No matching resolved conversations') }}</td></tr>
          </tbody>
        </table>
      </div>
      <div class="flex items-center justify-between gap-2 border-t border-outline-gray-2 px-3 py-3">
        <span class="text-xs text-ink-gray-5">{{ rows.length ? offset+1 : 0 }}–{{ offset+rows.length }} / {{ totals.total || 0 }}</span>
        <div class="flex gap-2"><Button :label="__('Previous')" :disabled="loading || offset===0" @click="page(-1)" /><Button :label="__('Next')" :disabled="loading || offset+rows.length>=Number(totals.total||0)" @click="page(1)" /></div>
      </div>
    </div>
  </div>
  <ResponsiveDialog v-model:open="detailOpen" :title="__('Rating investigation')" size="lg">
    <template v-if="selected">
      <div class="space-y-4">
        <div class="flex flex-wrap items-start justify-between gap-2">
          <div><p class="text-lg font-semibold">{{ selected.contact_name || selected.contact }}</p><p class="text-sm text-ink-gray-5">{{ selected.subject || selected.name }} · {{ selected.mobile_no || '' }}</p></div>
          <Badge :theme="selected.csat_score ? ratingTheme(selected.csat_score) : surveyTheme(selected.survey_status)" :label="selected.csat_score ? ratingLabel(selected.csat_score) : __(selected.survey_status)" />
        </div>
        <dl class="grid grid-cols-1 gap-3 rounded-lg border border-outline-gray-2 p-3 sm:grid-cols-2">
          <div v-for="field in evidence" :key="field.label"><dt class="text-xs text-ink-gray-5">{{ field.label }}</dt><dd class="mt-1 break-words text-sm font-medium">{{ field.value || '—' }}</dd></div>
        </dl>
        <div v-if="selected.resolution_note" class="rounded-lg bg-surface-gray-1 p-3"><h3 class="text-sm font-medium">{{ __('Resolution note') }}</h3><p class="mt-1 whitespace-pre-wrap break-words text-sm">{{ selected.resolution_note }}</p></div>
        <div v-if="selected.survey_status === 'Sending' || selected.survey_status === 'Uncertain'" class="rounded bg-surface-amber-1 p-3 text-sm text-ink-amber-7">{{ __('Delivery is not confirmed. The survey is not automatically resent to avoid duplicate messages.') }}</div>
        <div v-if="selected.survey_status === 'Not requested'" class="rounded bg-surface-gray-1 p-3 text-sm text-ink-gray-6">{{ __('No survey was recorded. Older resolutions may predate delivery tracking.') }}</div>
      </div>
    </template>
    <template #actions><div class="flex flex-wrap justify-end gap-2"><Button :label="__('Close')" @click="selected=null" /><Button variant="solid" icon-left="lucide-message-circle" :label="__('Open conversation')" @click="openConversation" /></div></template>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, ref, onMounted } from 'vue'
import { useRouter } from 'vue-router'
import { Badge, Button, FormControl, call } from 'frappe-ui'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { translate as __ } from '@/translation'
import { formatDateTime, errorMessage } from '@/utils/format'
const router=useRouter(), customer=ref(''), agent=ref(''), score=ref(''), status=ref('')
function dateString(date){return [date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-')}
function initialDates(){const today=new Date(), before=new Date(today);before.setDate(today.getDate()-30);return [dateString(before),dateString(today)]}
const [from,to]=initialDates(), start=ref(from), end=ref(to)
const rows=ref([]), totals=ref({}), agents=ref([]), loading=ref(false), error=ref(''), selected=ref(null), offset=ref(0), limit=30
const detailOpen=computed({get:()=>!!selected.value,set:v=>{if(!v)selected.value=null}})
const scoreOptions=[{label:__('All ratings'),value:''},...[3,2,1].map(v=>({label:ratingLabel(v),value:String(v)}))]
const statusOptions=[{label:__('All statuses'),value:''},...['Rated','Sent','Queued','Sending','Skipped','Uncertain','Not requested'].map(v=>({label:__(v),value:v}))]
function ratingLabel(v){return __(({3:'Great',2:'Okay',1:'Poor'})[v]||'Unrated')}
function ratingTheme(v){return ({3:'green',2:'orange',1:'red'})[v]||'gray'}
function surveyTheme(v){return ({Rated:'green',Sent:'blue',Skipped:'gray',Uncertain:'orange',Sending:'orange'})[v]||'gray'}
function stamp(v){return v ? formatDateTime(v) : '—'}
function percent(a,b){return Number(b) ? Math.round(100*Number(a||0)/Number(b))+'%' : '—'}
const cards=computed(()=>{const t=totals.value;return [
  {label:__('Resolved'),value:Number(t.total||0)},
  {label:__('Surveys sent'),value:Number(t.sent||0),subtitle:__('of resolved conversations')},
  {label:__('Ratings received'),value:Number(t.rated||0),subtitle:percent(t.rated,t.sent)+' '+__('response rate')},
  {label:__('Satisfaction'),value:percent(t.great,t.rated),subtitle:Number(t.great||0)+' '+__('Great'),color:'text-ink-green-5'},
  {label:__('Poor ratings'),value:Number(t.poor||0),subtitle:Number(t.okay||0)+' '+__('Okay'),color:'text-ink-red-5'},
]})
const reasons={survey_disabled:'Survey disabled in Inbox Rules',account_not_active_whatsapp:'Account is not active WhatsApp',contact_unavailable:'Contact disabled or missing phone',contact_opted_out:'Contact opted out',reply_window_closed:'24-hour WhatsApp reply window closed',provider_not_confirmed:'Provider did not confirm delivery',send_failed_or_unconfirmed:'Send failed or outcome unconfirmed'}
const evidence=computed(()=>{const r=selected.value||{};return [
  {label:__('Conversation reference'),value:r.name},{label:__('WhatsApp account'),value:r.whatsapp_account},
  {label:__('Assigned agent'),value:r.agent_name||r.assigned_to},{label:__('Resolved by'),value:r.resolver_name||r.resolved_by},
  {label:__('Resolved at'),value:stamp(r.resolved_at)},{label:__('Resolution reason'),value:r.resolution_reason},
  {label:__('Survey status'),value:__(r.survey_status||'Not requested')},{label:__('Provider status'),value:r.provider_status},
  {label:__('Queued at'),value:stamp(r.csat_queued_at)},{label:__('Survey sent at'),value:stamp(r.csat_asked_at)},
  {label:__('Rated at'),value:stamp(r.csat_at)},{label:__('Delivery detail'),value:r.csat_delivery_reason?__(reasons[r.csat_delivery_reason]||r.csat_delivery_reason):''},
]})
let generation=0, applied=null
async function load(reset){
  if(reset || !applied){
    offset.value=0
    applied={start:start.value?start.value+' 00:00:00':null,end:end.value?end.value+' 23:59:59':null,customer:customer.value.trim(),agent:agent.value,score:score.value,status:status.value}
  }
  const request=++generation;loading.value=true;error.value='';selected.value=null
  try{const data=await call('onechat.insights.ratings.report',{...applied,offset:offset.value,limit});if(request!==generation)return;rows.value=data.rows||[];totals.value=data.totals||{};agents.value=data.agents||[]}
  catch(e){if(request===generation){rows.value=[];totals.value={};error.value=errorMessage(e)}}
  finally{if(request===generation)loading.value=false}
}
function page(direction){offset.value=Math.max(0,offset.value+direction*limit);void load(false)}
function reset(){customer.value='';agent.value='';score.value='';status.value='';[start.value,end.value]=initialDates();void load(true)}
function openConversation(){const r=selected.value;if(!r)return;router.push(r.issue_access_state==='Verified'?{name:'IssueWorkspace',params:{issue:r.name}}:{name:'Inbox',params:{contact:r.contact}})}
onMounted(()=>load(true))
</script>
