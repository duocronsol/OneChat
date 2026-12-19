<template>
  <ResponsiveDialog v-model:open="open" :title="__('Assistant')" size="lg">
    <div class="flex flex-col gap-3">
      <p class="text-xs text-ink-gray-5">{{ __('Uses only the selected conversation’s recent messages. Asking sends that context to your configured Assistant provider. No records or messages are changed.') }}</p>
      <div v-if="!turns.length" class="flex flex-col items-center gap-3 py-3">
        <AssistantIcon class="size-12 text-ink-green-6" />
        <p class="text-base font-medium">{{ __('How can I help with this conversation?') }}</p>
        <div class="flex flex-wrap justify-center gap-2">
          <Button v-for="prompt in prompts" :key="prompt" variant="subtle" :label="prompt" :disabled="busy" @click="ask(prompt)" />
        </div>
      </div>
      <div v-else class="max-h-[45dvh] space-y-3 overflow-y-auto">
        <div v-for="(turn,i) in turns" :key="i" class="space-y-2">
          <p class="ml-8 rounded-4 bg-surface-gray-3 p-2 text-sm">{{ turn.question }}</p>
          <p v-if="turn.reply" class="whitespace-pre-wrap break-words text-sm">{{ turn.reply }}</p>
          <div v-if="turn.draft" class="rounded-4 border p-3">
            <p class="mb-2 text-xs text-ink-gray-5">{{ __('Suggested reply') }}</p>
            <p class="whitespace-pre-wrap break-words text-sm">{{ turn.draft }}</p>
            <Button v-if="canReply" class="mt-2" variant="solid" icon-left="lucide-corner-down-left" :label="__('Insert into reply')" @click="emit('insert',turn.draft)" />
          </div>
        </div>
      </div>
      <ErrorMessage :message="error" />
      <form class="flex items-end gap-2" @submit.prevent="ask(question)">
        <Textarea v-model="question" class="min-w-0 flex-1" :rows="2" :placeholder="__('Ask about this conversation…')" :disabled="busy" />
        <Button type="submit" variant="solid" icon="lucide-arrow-up" :label="__('Ask')" :disabled="!question.trim() || busy" :loading="busy" />
      </form>
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import { ref, watch, onBeforeUnmount } from 'vue'
import { Button, ErrorMessage, Textarea, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import AssistantIcon from '@/components/Inbox/AssistantIcon.vue'
import { translate as __ } from '@/translation'
import { errorMessage } from '@/utils/format'
const props=defineProps({issue:{type:String,required:true},canReply:Boolean})
const emit=defineEmits(['insert'])
const open=defineModel('open',{type:Boolean,default:false})
const prompts=[__('Summarise this conversation'),__('What is the customer asking for?'),__('Draft a reply to the customer')]
const question=ref(''), turns=ref([]), busy=ref(false), error=ref('')
let generation=0
function reset(){generation++;turns.value=[];question.value='';error.value='';busy.value=false}
watch(()=>props.issue,reset)
watch(open,value=>{if(!value)reset()})
onBeforeUnmount(reset)
async function ask(text){
  text=String(text||'').trim()
  if(!text || busy.value || !open.value)return
  const id=++generation, issue=props.issue
  busy.value=true;error.value='';question.value=''
  try{
    const result=await call('onechat.inbox.issue_workspace.assistant_ask',{name:issue,question:text})
    if(id===generation && open.value && issue===props.issue)turns.value.push({question:text,...result})
  }catch(err){if(id===generation)error.value=errorMessage(err)}
  finally{if(id===generation)busy.value=false}
}
</script>
