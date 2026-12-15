import { io } from 'socket.io-client'
import { reactive } from 'vue'
import { installNativeRealtime } from './nativeRealtime.js'

export const realtime = reactive({ connected: false, error: null })

let socket = null
let retryTimer
const subscribed = new Set()

function address() {
  const { protocol, hostname, port } = window.location
  const site = window.site_name || hostname

  if (!port) return `${protocol}//${hostname}/${site}`

  return protocol === 'https:' ? `${window.location.origin}/${site}` : `http://${hostname}:${window.socketio_port || 9000}/${site}`
}

export function useSocket() {
  if (socket) return socket

  socket = io(address(), {
    withCredentials: true,
    // Browser WebSockets carry Origin on the initial handshake. Same-origin
    // polling GETs may omit it, which Frappe's namespace middleware rejects.
    transports: ['websocket', 'polling'],
    tryAllTransports: true,
    reconnection: true,
    reconnectionDelayMax: 10000,
  })

  installNativeRealtime(socket)

  socket.on('connect', () => {
    clearTimeout(retryTimer)
    retryTimer = undefined
    realtime.connected = true
    realtime.error = null
    subscribed.forEach((doctype) => socket.emit('doctype_subscribe', doctype))
  })

  socket.on('disconnect', () => {
    realtime.connected = false
  })

  socket.on('connect_error', (error) => {
    realtime.connected = false
    realtime.error = error.message
    // Namespace middleware errors do not automatically reconnect.
    if (!socket.active && !retryTimer) retryTimer = setTimeout(() => {
      retryTimer = undefined
      if (!socket.connected && navigator.onLine) socket.connect()
    }, 15000)
  })
  const reconnect = () => { if (!socket.connected && !socket.active) socket.connect() }
  window.addEventListener('online', reconnect)
  window.addEventListener('focus', reconnect)

  return socket
}

export function subscribeDoctype(doctype) {
  const current = useSocket()
  if (subscribed.has(doctype)) return

  subscribed.add(doctype)
  if (current.connected) current.emit('doctype_subscribe', doctype)
}
