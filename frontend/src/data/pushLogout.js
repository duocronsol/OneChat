import { call } from 'frappe-ui'
// Logout from OneChat revokes only this browser, not other enrolled devices.
export async function revokeCurrentPushDevice() {
  if (!('serviceWorker' in navigator) || !window.isSecureContext) return
  const registration = await navigator.serviceWorker.getRegistration('/assets/onechat/frontend/sw.js')
  if (registration?.active?.scriptURL !== new URL('/assets/onechat/frontend/sw.js',location.origin).href) return
  const sub = await registration.pushManager.getSubscription()
  if (!sub) return
  try {
    const id = Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256', new TextEncoder().encode(sub.endpoint))), b=>b.toString(16).padStart(2,'0')).join('')
    await call('onechat.workspace.push_devices.revoke',{device_id:id})
  } finally {
    await sub.unsubscribe()
    for (const notification of await registration.getNotifications()) {
      if (notification.data?.onechat === true) notification.close()
    }
  }
}
