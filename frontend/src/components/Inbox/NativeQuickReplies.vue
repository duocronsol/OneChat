<template>
  <ResponsiveDialog v-model:open="open" :title="__('Quick replies')" size="md">
    <div class="space-y-3">
      <FormControl v-model="query" :placeholder="__('Search quick replies')" @keydown.enter.prevent="load"/>
      <Button :label="__('Search')" :loading="loading" @click="load"/>
      <div class="max-h-72 overflow-auto space-y-1">
        <button v-for="r in rows" :key="r.name" type="button" class="block w-full rounded-md border border-outline-gray-2 px-3 py-2 text-left hover:bg-surface-gray-2" @click="choose(r)">
          <p class="font-medium text-sm">/{{ r.shortcut }} · {{ r.title }}</p>
          <p class="whitespace-pre-wrap break-words text-xs text-ink-gray-6 line-clamp-3">{{ r.message }}</p>
        </button>
      </div>
      <p v-if="!loading&&!rows.length" class="text-sm text-ink-gray-5">{{ __('No matching text quick replies.') }}</p>
      <p class="text-xs text-ink-gray-5">{{ __('Text replies are inserted into your draft, not sent automatically. Attachment-based replies are not available here yet.') }}</p>
      <ErrorMessage :message="error"/>
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import {ref,watch,onBeforeUnmount} from 'vue'
import {Button,FormControl,ErrorMessage,call} from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import {translate as __} from '@/translation'
import {errorMessage} from '@/utils/format'
const props=defineProps({thread:{type:String,required:true}})
const open=defineModel('open',{type:Boolean,default:false})
const emit=defineEmits(['choose'])
const rows=ref([]),query=ref(''),loading=ref(false),error=ref('')
let epoch=0
async function load(){if(!open.value)return;const g=++epoch;loading.value=true;error.value='';try{const r=await call('onechat.collaboration.native_quick_replies.search',{thread:props.thread,query:query.value});if(g===epoch&&open.value)rows.value=r||[]}catch(e){if(g===epoch){rows.value=[];error.value=errorMessage(e)}}finally{if(g===epoch)loading.value=false}}
function choose(row){emit('choose',row);open.value=false}
watch(open,v=>{++epoch;rows.value=[];loading.value=false;if(v){query.value='';void load()}},{immediate:true})
onBeforeUnmount(()=>{++epoch})
</script>
