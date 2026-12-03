<template>
  <section class="mb-6 rounded-lg border border-outline-gray-2 bg-surface-white p-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <p class="text-base font-semibold text-ink-gray-9">{{ __('Communication health') }}</p>
        <p class="mt-1 text-sm text-ink-gray-5">{{ __('Check this device and the server before relying on incoming alerts.') }}</p>
      </div>
      <Button variant="subtle" :loading="busy" :label="__('Run checks')" @click="run" />
    </div>
    <div class="mt-3 divide-y divide-outline-gray-1">
      <div v-for="row in checks" :key="row.label" class="flex items-center justify-between gap-3 py-2.5 text-sm">
        <span class="text-ink-gray-8">{{ __(row.label) }}</span>
        <Badge :theme="row.theme" :label="__(row.value)" />
      </div>
    </div>
    <p class="mt-3 text-xs text-ink-gray-5">{{ __('This test uses a private realtime event, not a customer message. Background delivery requires explicit device enrollment; a provider acceptance is not proof of OS receipt. Browser permissions and device sleep can still affect alerts.') }}</p>
  </section>
</template>
<script setup>
import { computed, ref, onMounted } from 'vue'
import { Badge, Button, call } from 'frappe-ui'
import { realtime, useSocket } from '@/data/socket'
import { notifications } from '@/data/notifications'
import { testRealtime } from '@/data/deviceProbe'
import { translate as __ } from '@/translation'

const busy = ref(false)
const server = ref(null)
const probe = ref('untested')
const worker = ref('unknown')
const socket = useSocket()

function row(label, value, theme='gray') { return {label,value,theme} }
const checks = computed(() => [
  row('Realtime socket', realtime.connected ? 'Connected' : 'Disconnected', realtime.connected ? 'green' : 'red'),
  row('Realtime roundtrip', ({received:'Received', timeout:'Timed out', disconnected:'Disconnected', request_failed:'Request failed', untested:'Not tested'})[probe.value] || 'Not tested', probe.value === 'received' && realtime.connected ? 'green' : probe.value === 'untested' ? 'gray' : 'amber'),
  row('Redis connection', server.value?.redis === 'reachable' ? 'Reachable' : server.value ? 'Unavailable' : 'Not checked', server.value?.redis === 'reachable' ? 'green' : 'amber'),
  row('Realtime subscriber', server.value?.realtime_subscriber === 'present' ? 'Present' : server.value?.realtime_subscriber === 'absent' ? 'Absent' : 'Unknown', server.value?.realtime_subscriber === 'present' ? 'green' : 'amber'),
  row('Desktop permission', ({granted:'Granted', denied:'Blocked', default:'Not granted', unsupported:'Unsupported'})[notifications.permission] || 'Unknown', notifications.permission === 'granted' ? 'green' : 'amber'),
  row('Sound playback', !notifications.settings.sound ? 'Disabled' : notifications.audioReady ? 'Ready' : 'Needs interaction', notifications.settings.sound && notifications.audioReady ? 'green' : 'amber'),
  row('Service worker', ({controlled:'Controlling this page', registered:'Registered for this page', absent:'Not registered', unsupported:'Unsupported', unknown:'Not checked'})[worker.value], worker.value === 'controlled' ? 'green' : 'amber'),
  row('Automatic background alerts', 'Check device enrollment', 'gray'),
])

async function inspectWorker() {
  if (!('serviceWorker' in navigator)) {worker.value='unsupported';return}
  try {
    worker.value = navigator.serviceWorker.controller ? 'controlled' :
      (await navigator.serviceWorker.getRegistration(window.location.href)) ? 'registered' : 'absent'
  } catch {worker.value='unknown'}
}

async function run() {
  if (busy.value) return
  busy.value=true
  server.value=null
  probe.value='untested'
  try {
    const nonce=Array.from(crypto.getRandomValues(new Uint8Array(16)),b=>b.toString(16).padStart(2,'0')).join('')
    const [status,result] = await Promise.allSettled([
      call('onechat.workspace.communication_health.status'),
      testRealtime(socket, nonce => call('onechat.workspace.communication_health.probe', {nonce}), nonce),
      inspectWorker(),
    ])
    if (status.status==='fulfilled') server.value=status.value
    probe.value=result.status==='fulfilled' ? result.value : 'request_failed'
  } catch {probe.value='request_failed'}
  finally {busy.value=false}
}
onMounted(inspectWorker)
</script>
