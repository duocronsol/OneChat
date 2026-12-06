<template>
  <article class="mx-auto my-2 w-full max-w-sm rounded-lg border border-outline-gray-2 bg-surface-base px-3 py-3 text-sm">
    <div class="flex items-start gap-3">
      <span :class="['flex size-9 shrink-0 items-center justify-center rounded-full', active ? 'bg-surface-green-2 text-ink-green-7' : 'bg-surface-gray-2 text-ink-gray-6']">
        <span  :class="outgoing?'lucide-phone-outgoing size-4':'lucide-phone-incoming size-4'" aria-hidden="true" />
      </span>
      <div class="min-w-0 flex-1">
        <div class="flex flex-wrap items-center gap-2">
          <span class="font-medium text-ink-gray-9">{{ outgoing ? __('Outgoing WhatsApp call') : __('Incoming WhatsApp call') }}</span>
          <Badge :theme="active ? 'green' : failed ? 'red' : 'gray'" :label="__(row.status)" />
        </div>
        <p class="mt-0.5 text-xs text-ink-gray-5">
          {{ formatDateTime(row.creation) }}<template v-if="row.duration_seconds != null"> · {{ duration }}</template>
        </p>
        <p v-if="row.first_agent_at" class="mt-1 text-xs text-ink-gray-6">{{ outgoing ? __('Audio connected') : __('Agent answered') }}</p>
        <p v-else-if="row.first_prompt_at" class="mt-1 text-xs text-ink-gray-6">{{ __('IVR prompt completed') }}</p>
      </div>
    </div>
    <div v-if="row.unreviewed && !reviewed" class="mt-2 flex flex-col gap-1 border-t border-outline-gray-1 pt-2">
      <Button size="sm" variant="subtle" icon-left="lucide-check" :loading="reviewing" :label="__('Mark missed call reviewed')" @click="review" />
      <ErrorMessage :message="reviewError" />
    </div>
    <details v-if="row.steps?.length || row.accepted_at || row.ended_at || row.provider_accepted" class="mt-2 border-t border-outline-gray-1 pt-2">
      <summary class="cursor-pointer text-xs font-medium text-ink-gray-6">{{ __('Call journey') }}</summary>
      <div class="mt-2 flex flex-col gap-1.5 text-xs text-ink-gray-6">
        <div class="flex items-center gap-2"><span class="lucide-phone-incoming size-3.5 shrink-0" />{{ outgoing ? __('Outgoing call') : __('Incoming call') }}</div>
        <div v-if="row.accepted_at || row.provider_accepted" class="flex items-center gap-2"><span class="lucide-check size-3.5 shrink-0" />{{ outgoing ? __('Customer accepted') : __('Accepted by provider') }}</div>
        <div v-for="(step, index) in row.steps || []" :key="index" class="flex items-center gap-2"><span class="lucide-git-branch size-3.5 shrink-0" />{{ __(labels[step] || step.replaceAll('_', ' ')) }}</div>
        <div v-if="row.first_agent_at" class="flex items-center gap-2"><span class="lucide-headset size-3.5 shrink-0" />{{ outgoing ? __('Audio connected') : __('Agent answered') }}</div>
        <div v-if="row.ended_at" class="flex items-center gap-2"><span class="lucide-phone-off size-3.5 shrink-0" />{{ __('Call ended') }} · {{ formatDateTime(row.ended_at) }}</div>
      </div>
    </details>
  </article>
</template>
<script setup>
import { computed, ref } from 'vue'
import { Badge, Button, ErrorMessage, call } from 'frappe-ui'
import { formatDateTime, errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const props = defineProps({ row: { type: Object, required: true } })
const emit = defineEmits(['reviewed'])
const reviewing = ref(false), reviewed = ref(false), reviewError = ref('')
async function review() {
  if (reviewing.value) return
  reviewing.value=true;reviewError.value=''
  try {
    await call('onechat.calling.reviews.acknowledge',{name:props.row.name})
    reviewed.value=true
    emit('reviewed')
  } catch(e) {reviewError.value=errorMessage(e)}
  finally {reviewing.value=false}
}
const outgoing=computed(()=>props.row.direction==='Outbound')
const active = computed(() => ['Ringing','IVR','Queued','Connected','Held','Dispatching','Dialing','Connecting','Closing','Unknown'].includes(props.row.status))
const failed = computed(() => ['Failed', 'Missed', 'Rejected','Expired','Unknown'].includes(props.row.status))
const duration = computed(() => {
  const seconds = Math.max(0, Number(props.row.duration_seconds) || 0)
  return Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
})
const labels = { greeting: 'Greeting', menu: 'IVR menu', gather: 'Gather input', transfer_user: 'Route to agent', transfer_team: 'Route to team', goto_flow: 'Linked flow', hangup: 'End call', continue_chat: 'Continue in chat' }
</script>
