import { ref, shallowRef } from 'vue'
import { call } from 'frappe-ui'

const API = 'onechat.calling.agent'
const LEASE_API = 'onechat.calling.reservations'

function gather(pc, signal) {
  if (pc.iceGatheringState === 'complete') return Promise.resolve()
  return new Promise((resolve, reject) => {
    const finish = (err) => {
      clearTimeout(timer)
      pc.removeEventListener('icegatheringstatechange', onChange)
      signal.removeEventListener('abort', onAbort)
      if (err) reject(err)
      else resolve()
    }
    const onChange = () => { if (pc.iceGatheringState === 'complete') finish() }
    const onAbort = () => finish(new Error('Call cancelled'))
    const timer = setTimeout(() => finish(new Error('ICE gathering timed out')), 10000)
    pc.addEventListener('icegatheringstatechange', onChange)
    signal.addEventListener('abort', onAbort, { once: true })
    if (signal.aborted) onAbort()
    else onChange()
  })
}

function createVoiceCall() {
  const active = ref(null)
  const busy = ref(false)
  const state = ref('idle')
  const muted = ref(false)
  const remote = shallowRef(null)
  const pending = ref(null)
  const pendingDeadline = ref(0)
  let pc, stream, controller, lease, pendingTimer
  let attempt = 0

  function cancelLease(item) {
    if (item?.token) return call(LEASE_API + '.cancel', { name: item.name, token: item.token }).catch(() => {})
    return Promise.resolve()
  }

  function release() {
    ++attempt
    clearTimeout(pendingTimer)
    const oldLease = lease
    lease = null
    if (oldLease) void cancelLease(oldLease)
    pending.value = null
    pendingDeadline.value = 0
    controller?.abort()
    controller = null
    if (pc) {
      pc.ontrack = null
      pc.onconnectionstatechange = null
      pc.close()
    }
    pc = null
    stream?.getTracks().forEach(track => track.stop())
    stream = null
    remote.value = null
    active.value = null
    muted.value = false
    busy.value = false
    state.value = 'idle'
  }

  async function answer(row) {
    if (busy.value || active.value) return
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) throw new Error('Microphone and WebRTC require a secure browser context.')
    const id = ++attempt
    let claimed = ''
    busy.value = true
    state.value = 'reserving'
    pending.value = row
    controller = new AbortController()
    const signal = controller.signal
    try {
      const reserved = await call(LEASE_API + '.reserve', { name: row.name })
      if (id !== attempt) {
        await cancelLease({ name: row.name, token: reserved.token })
        return
      }
      if (reserved.required && (!reserved.token || reserved.seconds <= 0)) {
        await cancelLease({ name: row.name, token: reserved.token })
        throw new Error('Call reservation expired.')
      }
      lease = reserved.required ? { name: row.name, token: reserved.token } : null
      const seconds = reserved.required ? Math.min(45, reserved.seconds) : 45
      pendingDeadline.value = Date.now() + seconds * 1000
      pendingTimer = setTimeout(() => { if (id === attempt && !active.value) release() }, seconds * 1000)
      state.value = 'microphone'
      // The browser permission dialog itself cannot be cancelled. Stop any
      // media stream that arrives after the reservation or attempt ends.
      const audio = await new Promise((resolve, reject) => {
        const abort = () => reject(new Error('Call connection cancelled or expired.'))
        signal.addEventListener('abort', abort, { once: true })
        navigator.mediaDevices.getUserMedia({ audio: true, video: false }).then(media => {
          signal.removeEventListener('abort', abort)
          if (signal.aborted || id !== attempt) { media.getTracks().forEach(track => track.stop()); reject(new Error('Call connection cancelled.')) }
          else resolve(media)
        }, error => { signal.removeEventListener('abort', abort); reject(error) })
        if (signal.aborted) abort()
      })
      if (id !== attempt) { audio.getTracks().forEach(track => track.stop()); return }
      stream = audio
      state.value = 'negotiating'
      const iceServers = await call(API + '.ice_config')
      if (id !== attempt) return
      const peer = new RTCPeerConnection({ iceServers })
      pc = peer
      stream.getAudioTracks().forEach(track => peer.addTrack(track, stream))
      peer.ontrack = event => {
        if (id !== attempt) return
        remote.value = event.streams[0] || new MediaStream([event.track])
      }
      peer.onconnectionstatechange = () => {
        if (id !== attempt) return
        state.value = peer.connectionState
      }
      await peer.setLocalDescription(await peer.createOffer())
      await gather(peer, signal)
      if (id !== attempt) return
      // The server now owns the claim under its row lock. Do not cancel the
      // lease timer during the final RPC and accidentally abandon a live claim.
      clearTimeout(pendingTimer)
      state.value = 'connecting'
      const result = await call(API + '.answer', { name: row.name, sdp: peer.localDescription.sdp, reservation_token: lease?.token })
      if (result.error) throw new Error(result.error)
      if (!result.sdp) throw new Error('No remote media answer')
      if (id !== attempt) {
        await call(API + '.command', { name: row.name, op: 'hangup' }).catch(() => {})
        return
      }
      claimed = row.name
      lease = null
      pending.value = null
      pendingDeadline.value = 0
      active.value = result.call
      await peer.setRemoteDescription({ type: 'answer', sdp: result.sdp })
    } catch (err) {
      if (claimed && id === attempt) await call(API + '.command', { name: claimed, op: 'hangup' }).catch(() => {})
      if (id === attempt) { release(); throw err }
      // An explicitly cancelled or expired attempt cannot update a new call.
    } finally {
      if (id === attempt) busy.value = false
    }
  }

  function toggleMute() {
    if (!stream || !active.value) return
    muted.value = !muted.value
    stream.getAudioTracks().forEach(track => { track.enabled = !muted.value })
  }
  async function control(op) {
    if (!active.value || busy.value) return
    busy.value = true
    try {
      const id = attempt
      const result = await call(API + '.command', { name: active.value.name, op })
      if (id !== attempt) return
      if (op === 'hangup' || ['Completed', 'Missed', 'Rejected', 'Failed'].includes(result.status)) release()
      else active.value = result
    } finally { busy.value = false }
  }
  async function transfer(team) {
    if (!active.value || busy.value || !team) return
    const id = attempt
    busy.value = true
    try {
      await call(API + '.transfer', { name: active.value.name, team })
      if (id === attempt) release()
    } finally { if (id === attempt) busy.value = false }
  }
  async function heartbeat() {
    if (!active.value || busy.value) return
    const id = attempt
    const result = await call(API + '.heartbeat', { name: active.value.name })
    if (id !== attempt || busy.value) return
    if (!['Connected', 'Held'].includes(result.status)) release()
    else active.value = result
  }
  return { active, busy, state, muted, remote, pending, pendingDeadline, answer, toggleMute, control, transfer, heartbeat, release }
}

// One media session for the lifetime of the OneChat SPA, not per route.
let instance
export function useVoiceCall() {
  return instance || (instance = createVoiceCall())
}
