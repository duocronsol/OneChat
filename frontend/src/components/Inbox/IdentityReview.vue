<template>
  <section class="mt-5 space-y-2 rounded-lg border border-outline-gray-2 p-3">
    <h3 class="text-sm font-medium">{{ __('Agent identity review') }}</h3>
    <p class="text-xs text-ink-gray-5">{{ __('Review existing User or Employee links. This never merges conversations or verifies a WhatsApp number.') }}</p>
    <Button variant="subtle" icon-left="lucide-user-round-search" :label="__('Review identity')" :loading="busy" @click="review"/>
    <template v-if="result">
      <Badge :theme="result.state==='conflict'?'amber':'gray'" :label="__(labels[result.state])"/>
      <div v-for="candidate in result.candidates" :key="candidate.user" class="rounded-md bg-surface-gray-2 p-2 text-xs">
        <p class="break-all font-medium">{{ candidate.user }}</p>
        <p class="mt-1 text-ink-gray-5">{{ candidate.evidence.map(e=>__(evidence[e]||e)).join(' · ') }}</p>
      </div>
      <p class="text-xs text-ink-gray-5">{{ __('WhatsApp ownership not verified.') }}</p>
    </template>
    <ErrorMessage :message="error"/>
  </section>
</template>
<script setup>
import {ref,onBeforeUnmount} from 'vue'
import {Button,Badge,ErrorMessage,call} from 'frappe-ui'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const props=defineProps({contact:{type:String,required:true}})
const result=ref(null),busy=ref(false),error=ref('')
const labels={candidate:'Possible agent association',conflict:'Conflicting agent associations',unclassified:'No explicit agent association'}
const evidence={linked_user:'Linked User',linked_employee:'Linked Employee'}
let alive=true
async function review(){if(busy.value)return;busy.value=true;error.value='';result.value=null;try{const r=await call('onechat.collaboration.identity_review.preview',{contact:props.contact});if(alive)result.value=r}catch(e){if(alive)error.value=errorMessage(e)}finally{if(alive)busy.value=false}}
onBeforeUnmount(()=>{alive=false})
</script>
