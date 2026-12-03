<template>
  <section class="mt-4 rounded-lg border border-outline-gray-2 p-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <p class="text-base font-semibold text-ink-gray-9">{{ __('Background notifications') }}</p>
        <p class="mt-1 text-sm text-ink-gray-5">{{ __('Enable this browser for background call and message alerts. Delivery depends on browser and operating-system permissions.') }}</p>
      </div>
      <Badge :theme="current ? 'green' : 'gray'" :label="current ? (automatic ? __('Alerts enabled') : __('Test only')) : __('Not enrolled')" />
    </div>
    <div class="mt-3 flex flex-wrap gap-2">
      <Button :disabled="!ready || busy" :loading="busy" :label="current && automatic ? __('Renew this device') : __('Enable automatic alerts')" @click="enable" />
      <Button variant="subtle" :disabled="!current || busy" :label="__('Send background test')" @click="sendTest" />
      <Button variant="subtle" :disabled="!current || busy" :label="__('Disable this device')" @click="disable" />
      <Button variant="ghost" :disabled="busy" :label="__('Refresh devices')" @click="refresh" />
    </div>
    <p class="mt-2 text-sm text-ink-gray-6" role="status">{{ __(hint) }}</p>
    <div v-if="devices.length" class="mt-3 divide-y divide-outline-gray-1">
      <div v-for="(device, i) in devices" :key="device.id" class="flex items-center justify-between gap-3 py-2 text-sm">
        <div>
          <p>{{ device.id === current ? __('This device') : __('Enrolled device') + ' ' + (i+1) }}</p>
          <p class="text-xs text-ink-gray-5">{{ __('Expires') }}: {{ device.expires_at }}</p>
        </div>
        <Button size="sm" variant="subtle" :disabled="busy" :label="__('Revoke')" @click="revoke(device.id)" />
      </div>
    </div>
  </section>
</template>
<script setup>
import { ref, onMounted } from 'vue'
import { Badge, Button, call } from 'frappe-ui'
import { translate as __ } from '@/translation'
const METHOD = 'onechat.workspace.push_devices.'
const ready = ref(false), busy = ref(false), current = ref(null), devices = ref([])
const automatic = ref(false)
const hint = ref('Checking device readiness.')
let registration, publicKey
function bytes(key) {
  return Uint8Array.from(atob(key.replaceAll('-', '+').replaceAll('_', '/') + '='.repeat((4-key.length%4)%4)), c=>c.charCodeAt(0))
}
async function idOf(subscription) {
  if (!subscription) return null
  return Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(subscription.endpoint))), b=>b.toString(16).padStart(2,'0')).join('')
}
async function refresh() {
  ready.value=false; current.value=null; automatic.value=false
  if (!window.isSecureContext || !('serviceWorker' in navigator) || !('PushManager' in window) || !('Notification' in window)) {
    hint.value='This browser does not support Web Push in its current context.';return
  }
  try {
    const [config, rows] = await Promise.all([call(METHOD+'configuration'),call(METHOD+'devices')])
    devices.value=rows
    publicKey=config.public_key
    registration=await navigator.serviceWorker.getRegistration('/assets/onechat/frontend/sw.js')
    const expected=new URL('/assets/onechat/frontend/sw.js',location.origin).href
    if (!config.ready || !registration?.active || registration.active.scriptURL!==expected) {
      hint.value='Push identity or OneChat service worker is not ready. Reload once after deployment.';return
    }
    const id=await idOf(await registration.pushManager.getSubscription())
    current.value=rows.some(row=>row.id===id) ? id : null
    automatic.value=Boolean(rows.find(row=>row.id===id)?.automatic_alerts)
    ready.value=true
    hint.value=Notification.permission==='denied' ? 'Browser notifications are blocked in site settings.' : 'Enrollment is optional and expires after 30 days.'
  } catch {hint.value='Could not check background notification readiness.'}
}
async function enable() {
  if (!ready.value || busy.value) return
  busy.value=true
  try {
    if (await Notification.requestPermission()!=='granted') {hint.value='Notification permission was not granted.';return}
    let sub=await registration.pushManager.getSubscription()
    if (!sub) sub=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:bytes(publicKey)})
    const expected=bytes(publicKey), existing=sub.options?.applicationServerKey
    if (!existing || new Uint8Array(existing).length!==expected.length || !new Uint8Array(existing).every((b,i)=>b===expected[i])) {hint.value='This browser has a subscription for a different key. Revoke it before enrolling.';return}
    await call(METHOD+'enroll',{subscription:JSON.stringify(sub.toJSON()), automatic_alerts:1})
    await refresh()
    hint.value='Automatic alerts enabled for this device. Send a background test to verify delivery.'
  } catch {hint.value='Enrollment failed. Check browser permission or existing account ownership.'}
  finally {busy.value=false}
}
async function revoke(id) {
  if (busy.value) return
  busy.value=true
  try {
    await call(METHOD+'revoke',{device_id:id})
    const sub=await registration?.pushManager.getSubscription()
    if (sub && await idOf(sub)===id) await sub.unsubscribe()
    await refresh()
    hint.value='Device revoked.'
  } catch {hint.value='Could not complete device removal. Refresh devices to verify.'}
  finally {busy.value=false}
}
function disable(){if(current.value) return revoke(current.value)}
async function sendTest() {
  busy.value=true
  try {
    const result=await call('onechat.workspace.push_delivery.test',{device_id:current.value})
    hint.value=({accepted:'Push service accepted the test. Check your system notifications.',expired:'Subscription expired; enroll this device again.',rate_limited:'Wait 30 seconds before another test.',not_ready:'Device or site identity is not ready.',failed:'Push service rejected the test or was unreachable.',unknown:'Delivery outcome is unknown. Check system notifications.'})[result.state] || 'Test unavailable.'
    if(result.state==='expired') await refresh()
  } catch {hint.value='Unable to send the background test.'}
  finally {busy.value=false}
}
onMounted(refresh)
</script>
