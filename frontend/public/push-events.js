/* OneChat service worker: fixed, generic, versioned notifications only. */
self.addEventListener('push', event => {
  let payload
  try { payload = event.data?.json() } catch { return }
  if (!payload || payload.version !== 1 || payload.kind !== 'test') return
  event.waitUntil(self.registration.showNotification('OneChat', {
    body: 'Background notification test. Open OneChat to continue.',
    tag: 'onechat-push-test',
    icon: '/assets/onechat/frontend/onechat-mark.svg',
    data: { onechat: true },
  }))
})
self.addEventListener('notificationclick', event => {
  if (event.notification.data?.onechat !== true) return
  event.notification.close()
  event.waitUntil((async () => {
    const target = new URL('/onechat', self.location.origin)
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
    const existing = windows.find(client => {
      const url = new URL(client.url)
      return url.origin === target.origin && (url.pathname === '/onechat' || url.pathname.startsWith('/onechat/'))
    })
    if (existing) return existing.focus()
    return self.clients.openWindow(target.href)
  })())
})
