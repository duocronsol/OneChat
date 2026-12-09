<template>
  <section class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4">
    <div class="flex flex-wrap items-end gap-2">
      <div class="mr-auto"><h2 class="font-medium">{{ __('Calling analytics') }}</h2><p class="text-xs text-ink-gray-5">{{ __('Visible finished calls across transports') }}</p></div>
      <FormControl v-model="days" type="select" :label="__('Period')" :options="periods"/>
      <Button :disabled="loading" variant="subtle" icon-left="lucide-refresh-cw" :label="__('Quick sample')" @click="load"/>
      <Button v-if="!loading" variant="solid" :label="__('Calculate full period')" @click="loadFull"/>
      <Button v-else variant="subtle" :label="__('Cancel')" @click="cancel"/>
    </div>
    <ErrorMessage :message="error"/>
    <template v-if="report">
      <div class="grid grid-cols-2 gap-2 sm:grid-cols-4">
        <div v-for="metric in metrics" :key="metric.label" class="rounded-4 bg-surface-gray-2 p-3">
          <p class="text-xs text-ink-gray-6">{{ __(metric.label) }}</p><p class="text-lg font-semibold tabular-nums">{{ metric.value }}</p>
        </div>
      </div>
      <div v-for="(value,key) in report.transports" :key="key" class="space-y-1">
        <div class="flex justify-between gap-2 text-xs"><span>{{ __(key) }}</span><span>{{ value.agent_connected }} / {{ value.total }} {{ __('connected') }}</span></div>
        <div class="h-2 overflow-hidden rounded-full bg-surface-gray-3"><div class="h-full rounded-full bg-surface-green-5" :style="{width:(value.answer_rate||0)+'%'}"/></div>
      </div>
      <div v-if="report.total.daily.length" class="space-y-1">
        <p class="text-xs font-medium">{{ __('Daily volume') }}</p>
        <div class="flex h-20 items-end gap-px overflow-hidden" :aria-label="__('Daily volume of visible calls')">
          <div v-for="day in report.total.daily" :key="day.day" class="flex min-w-0 flex-1 flex-col justify-end" :title="day.day+': '+day.total">
            <div class="rounded-t-sm bg-surface-gray-5" :style="{height:Math.max(3,day.total/maxDaily*74)+'px'}"/>
          </div>
        </div>
        <p class="flex justify-between text-2xs text-ink-gray-5"><span>{{ report.total.daily[0].day }}</span><span>{{ report.total.daily.at(-1).day }}</span></p>
      </div>
      <p v-if="report.full" class="text-xs text-ink-gray-5">{{ report.complete?__('Full period scan completed using current access at each page. This is not an atomic database snapshot. Duration includes hold time.'):__('Partial period scan — still calculating or cancelled. These are not full period totals.') }}</p>
      <p v-else class="text-xs text-ink-gray-5">{{ __('Bounded recent sample, not an exhaustive period total: at most {0} records per transport before access filtering. Post-connection duration includes hold time.').format(report.limit_per_transport) }}</p>
    </template>
    <p v-else class="text-xs text-ink-gray-5">{{ __('Calculate on demand to avoid adding work to the live call refresh loop.') }}</p>
  </section>
</template>
<script setup>
import {computed,ref,watch,onBeforeUnmount} from 'vue'
import {Button,ErrorMessage,FormControl,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
import {appendPeriod,mergeAnalytics} from '@/utils/periodAnalytics'
const days=ref('7'),loading=ref(false),report=ref(null),error=ref('')
const periods=[7,30,90].map(n=>({label:n+' '+__('days'),value:String(n)}))
let generation=0
watch(days,()=>{generation++;report.value=null;loading.value=false;error.value=''})
onBeforeUnmount(()=>generation++)
async function load(){if(loading.value)return;const g=++generation;loading.value=true;error.value='';report.value=null
 try{const r=await call('onechat.calling.analytics.summary',{days:Number(days.value)});if(g===generation)report.value=r}
 catch(e){if(g===generation)error.value=errorMessage(e)}
 finally{if(g===generation)loading.value=false}
}
function cancel(){generation++;loading.value=false}
async function loadFull(){
 if(loading.value)return
 const g=++generation,period=Number(days.value)
 loading.value=true;error.value=''
 report.value={full:true,complete:false,transports:{Inbound:mergeAnalytics(),Outbound:mergeAnalytics(),Internal:mergeAnalytics()},total:mergeAnalytics()}
 let continuation=null
 try{
  do{
   const page=await call('onechat.calling.analytics.period_page',{days:period,...(continuation?{continuation}:{})})
   if(g!==generation)return
   report.value=appendPeriod(report.value,page)
   continuation=page.continuation
   // Yield between bounded requests; cancellation never starts another page.
   if(continuation)await new Promise(resolve=>setTimeout(resolve,80))
   if(g!==generation)return
  }while(continuation)
  report.value={...report.value,complete:true}
 }catch(e){if(g===generation)error.value=errorMessage(e)}
 finally{if(g===generation)loading.value=false}
}
const duration=n=>n==null?'—':Math.floor(n/60)+':'+String(n%60).padStart(2,'0')
const metrics=computed(()=>{const s=report.value?.total||{};return [
 {label:'Visible calls',value:s.total||0},{label:'Connection rate',value:s.answer_rate==null?'—':s.answer_rate+'%'},
 {label:'Average wait',value:duration(s.average_wait_seconds)},{label:'Average duration',value:duration(s.average_duration_seconds)}
]})
const maxDaily=computed(()=>Math.max(1,...(report.value?.total.daily||[]).map(d=>d.total)))
</script>
