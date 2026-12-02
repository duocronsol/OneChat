import { ref, shallowRef } from 'vue'
import { call } from 'frappe-ui'

const API = 'onechat.calling.agent'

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
  let pc, stream, controller
  let attempt = 0

  function release() {
    ++attempt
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
    state.value = 'connecting'
    controller = new AbortController()
    const signal = controller.signal
    try {
      const audio = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
      if (id !== attempt) { audio.getTracks().forEach(track => track.stop()); return }
      stream = audio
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
      const result = await call(API + '.answer', { name: row.name, sdp: peer.localDescription.sdp })
      if (result.error) throw new Error(result.error)
      if (!result.sdp) throw new Error('No remote media answer')
      if (id !== attempt) {
        await call(API + '.command', { name: row.name, op: 'hangup' }).catch(() => {})
        return
      }
      claimed = row.name
      active.value = result.call
      await peer.setRemoteDescription({ type: 'answer', sdp: result.sdp })
    } catch (err) {
      if (claimed && id === attempt) await call(API + '.command', { name: claimed, op: 'hangup' }).catch(() => {})
      if (id === attempt) release()
      throw err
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
  return { active, busy, state, muted, remote, answer, toggleMute, control, transfer, heartbeat, release }
}

// One media session for the lifetime of the OneChat SPA, not per route.
let instance
export function useVoiceCall() {
  return instance || (instance = createVoiceCall())
}
