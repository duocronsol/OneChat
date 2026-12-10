<template>
  <section v-if="active || busy || background" class="onechat-docked-call fixed bottom-[calc(5rem+env(safe-area-inset-bottom))] left-3 right-3 z-40 flex flex-col gap-2 rounded-6 border border-outline-gray-2 bg-surface-base p-3 shadow-lg sm:bottom-6 sm:left-auto sm:right-6 sm:w-[360px]" aria-label="WhatsApp call">
    <div class="flex items-center gap-2">
      <span class="lucide-phone-call size-5 text-ink-green-3" aria-hidden="true" />
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium">{{ active?.contact || pending?.contact || (active?__('Routed WhatsApp call'):__('Connecting call')) }}</p>
        <p class="text-xs text-ink-gray-5">{{ holdBlocked ? __('Audio paused — awaiting confirmation') : active ? __(active.status) : __('Connecting') }} · {{ __(state) }} <span v-if="active">· {{ elapsed }}</span></p>
      </div>
      <Button variant="ghost" :icon="expanded ? 'lucide-chevron-down' : 'lucide-chevron-up'" :label="expanded ? __('Minimize') : __('Expand')" @click="expanded = !expanded" />
    </div>
    <ErrorMessage :message="error || (holdError ? __(holdError) : '')" />
    <div v-if="holdIntent && active && holdBlocked" class="flex gap-2">
      <Button size="sm" variant="subtle" :label="holdIntent==='hold'?__('Retry hold'):__('Retry resume')" :disabled="busy || mixed.switching.value" @click="run(holdIntent)" />
      <Button v-if="holdIntent==='hold'" size="sm" variant="subtle" :label="__('Resume explicitly')" :disabled="busy || mixed.switching.value" @click="run('resume')" />
    </div>
    <div v-if="pending && !active" class="flex flex-wrap items-center gap-2">
      <p class="flex-1 text-xs text-ink-gray-5">{{ state === 'connecting' ? __('Finishing connection') : pendingDeadline ? __('Connection window: {0}s').format(remaining) : __('Reserving call') }}</p>
      <Button v-if="state !== 'connecting'" size="sm" variant="subtle" :label="__('Cancel connection')" @click="cancelPending" />
    </div>
    <div v-if="background" class="rounded-4 border border-outline-gray-2 bg-surface-gray-1 p-2">
      <div class="flex items-center gap-2"><span class="lucide-pause size-4 text-ink-gray-6"/><div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ background.contact || __('Routed WhatsApp call') }}</p><p class="text-xs text-ink-gray-5">{{ __(background.status) }} · {{ __('Second call') }}</p></div></div>
      <div class="mt-2 flex gap-2">
        <Button size="sm" :label="__('Switch calls')" :disabled="busy || !active || background.status!=='Held'" @click="runSwap"/>
        <Button size="sm" theme="red" variant="subtle" :label="__('End held call')" :disabled="busy" @click="runEndHeld"/>
      </div>
    </div>
    <audio ref="audio" v-show="expanded && active" autoplay playsinline controls class="w-full" />
    <div v-if="active" class="flex flex-wrap gap-1.5">
      <Button size="sm" :icon-left="muted ? 'lucide-mic-off' : 'lucide-mic'" :label="muted ? __('Unmute') : __('Mute')" @click="toggleMute" />
      <Button size="sm" :label="active.status === 'Held' ? __('Resume') : __('Hold')" :disabled="busy || holdBlocked || mixed.switching.value || (active.status==='Held' && outbound.active.value && outbound.active.value.status!=='Held')" @click="run(active.status === 'Held' ? 'resume' : 'hold')" />
      <Button v-if="mixed.canSwap()" size="sm" icon-left="lucide-arrow-right-left" :label="__('Switch calls')" @click="mixed.swap()"/>
      <Button size="sm" icon-left="lucide-book-user" :label="__('Phonebook')" @click="ui.dialerDialog=!ui.dialerDialog" />
      <Button size="sm" theme="red" variant="solid" icon-left="lucide-phone-off" :label="__('End')" :loading="busy" @click="run('hangup')" />
    </div>
    <template v-if="active && expanded">
      <Button v-if="active.contact" variant="subtle" size="sm" :label="__('Open conversation')" @click="router.push({ name: 'Inbox', params: { contact: active.contact } })" />
      <Button v-if="active.can_move_handset && !moving" variant="subtle" size="sm" :label="__('Move to WhatsApp handset')" :disabled="busy || !!background || !!outbound.active.value || holdBlocked || active.status!=='Connected'" @click="moveToHandset"/>
      <div v-if="moving" class="rounded-4 bg-surface-gray-2 p-2 text-xs"><p>{{ __('Preparing your handset. The browser call stays connected until the new endpoint is confirmed.') }}</p><Button size="sm" variant="ghost" :label="__('Cancel move')" @click="cancelHandsetMove"/></div>
      <div v-if="attendedPending" class="rounded-4 bg-surface-gray-2 p-2 text-xs">
        <p>{{ __('Attended transfer') }} · {{ __(active.attended_phase) }}</p>
        <Button v-if="['offered','preparing'].includes(active.attended_phase)" variant="ghost" size="sm" :label="__('Cancel transfer')" @click="cancelAttended"/>
      </div>
      <Button v-else-if="active.attended_enabled && active.status==='Held' && internal.active.value?.anchored && internal.active.value.status==='Connected'" variant="solid" size="sm" :label="__('Transfer to consulting agent')" @click="beginAttended"/>
      <Button variant="subtle" size="sm" :label="__('Transfer')" :disabled="busy || attendedPending || mixed.switching.value || !!outbound.active.value" @click="openTransfer" />
      <div v-if="transferOpen" class="flex flex-col gap-2">
        <FormControl v-model="target" type="select" :options="options" :label="__('Transfer to agent or team')" />
        <p class="text-xs text-ink-gray-5">{{ __('This hands the caller over without consultation. The destination must answer before the queue expires.') }}</p>
        <Button :label="__('Transfer call')" variant="solid" :loading="busy" :disabled="!target" @click="sendTransfer" />
        <Button variant="ghost" :label="__('Cancel')" :disabled="busy" @click="transferOpen = false" />
      </div>
    </template>
  </section>
</template>
<script setup>
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import {useUI} from '@/stores/ui'
import { Button, ErrorMessage, FormControl, call, toast } from 'frappe-ui'
import { useVoiceCall } from '@/composables/useVoiceCall'
import { useOutboundCall } from '@/composables/useOutboundCall'
import { useInternalCall } from '@/composables/useInternalCall'
import { useMixedCall } from '@/composables/useMixedCall'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'
const router = useRouter(),ui=useUI()
const { active, busy, state, muted, moving, moveHandset, cancelMove, remote, pending, pendingDeadline, holdBlocked, holdError, holdIntent, background,swap,endHeld,cancelPending,toggleMute, control, transfer, heartbeat, release } = useVoiceCall()
const outbound=useOutboundCall(),mixed=useMixedCall(),internal=useInternalCall()
const voice=useVoiceCall()
const attendedPending=computed(()=>['offered','preparing','commit','abort'].includes(active.value?.attended_phase))
async function beginAttended(){try{await voice.beginAttended(internal.active.value.name)}catch(e){error.value=errorMessage(e)}}
async function cancelAttended(){try{await voice.cancelAttended()}catch(e){error.value=errorMessage(e)}}
const audio = ref(null)
const expanded = ref(true)
const error = ref('')
const transferOpen = ref(false)
const options = ref([])
const target = ref('')
const seconds = ref(0)
const remaining = ref(0)
let began = 0
let timer
let polling = false
let lastBeat = 0
let failures = 0
const elapsed = computed(() => String(Math.floor(seconds.value / 60)).padStart(2, '0') + ':' + String(seconds.value % 60).padStart(2, '0'))
watch(() => active.value?.name, name => { began = name ? Date.now() : 0; failures = 0; seconds.value = 0; transferOpen.value = false; error.value = ''; expanded.value = true })
watch([remote, audio], async () => {
  await nextTick()
  if (audio.value) {
    audio.value.srcObject = remote.value
    if (remote.value) audio.value.play().catch(() => {})
  }
})
async function tick() {
  remaining.value = Math.max(0, Math.ceil((pendingDeadline.value - Date.now()) / 1000))
  if (!active.value&&!background.value) return
  seconds.value = Math.max(0, Math.floor((Date.now() - began) / 1000))
  if (polling || Date.now() - lastBeat < 4000) return
  polling = true
  lastBeat = Date.now()
  try { await heartbeat(); failures = 0 } catch (err) {
    error.value = errorMessage(err)
    if (++failures === 3) toast.error(__('Unconfirmed call audio paused. A lost leg is released automatically.'))
  }
  finally { polling = false }
}
async function run(op) {
  error.value = ''
  try { await control(op) } catch (err) { error.value = errorMessage(err) }
}
async function moveToHandset(){error.value="";try{await moveHandset()}catch(e){error.value=errorMessage(e)}}
async function cancelHandsetMove(){try{await cancelMove()}catch(e){error.value=errorMessage(e)}}
async function runSwap(){error.value='';try{if(!await swap())error.value=__('Switch could not be confirmed. Resume a held call explicitly.')}catch(e){error.value=errorMessage(e)}}
async function runEndHeld(){error.value='';try{await endHeld()}catch(e){error.value=errorMessage(e)}}
async function openTransfer() {
  const name = active.value?.name
  if (!name || busy.value) return
  try {
    const rows = await call('onechat.calling.agent.transfer_destinations', { name })
    if (active.value?.name !== name) return
    options.value = [{ label: __('Select destination'), value: '' }, ...(rows.agents || []).map(a => ({ label: __('Agent') + ': ' + a.label, value: 'agent:' + a.user })), ...(rows.teams || []).map(team => ({ label: __('Team') + ': ' + team, value: 'team:' + team }))]
    target.value = ''; transferOpen.value = true
  } catch (err) { error.value = errorMessage(err) }
}
async function sendTransfer() {
  const i=target.value.indexOf(':')
  if(i<0)return
  try { if(await transfer(target.value.slice(i+1),target.value.slice(0,i))) transferOpen.value = false } catch (err) { error.value = errorMessage(err) }
}
function leaving(event) {
  if (!active.value && !busy.value&&!background.value) return
  event.preventDefault(); event.returnValue = ''
}
onMounted(() => { timer = setInterval(tick, 1000); window.addEventListener('beforeunload', leaving) })
onBeforeUnmount(() => { clearInterval(timer); window.removeEventListener('beforeunload', leaving); release() })
</script>
