// A successful RPC alone is not proof of realtime delivery.
export function testRealtime(socket, send, nonce, timeoutMs = 6000) {
  return new Promise(resolve => {
    if (!socket.connected) { resolve('disconnected'); return }
    let timer
    let finished = false
    const finish = state => {
      if (finished) return
      finished = true
      clearTimeout(timer)
      socket.off('onechat_device_probe', onEvent)
      socket.off('disconnect', onDisconnect)
      resolve(state)
    }
    const onEvent = data => { if (data?.nonce === nonce) finish('received') }
    const onDisconnect = () => finish('disconnected')
    socket.on('onechat_device_probe', onEvent)
    socket.on('disconnect', onDisconnect)
    timer = setTimeout(() => finish('timeout'), timeoutMs)
    Promise.resolve().then(() => send(nonce)).catch(() => finish('request_failed'))
  })
}
