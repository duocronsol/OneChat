import { ref, shallowRef } from 'vue'
import { call } from 'frappe-ui'
import { gatherVoiceIce } from './voiceIce.js'
import {callMediaOwner} from '../utils/callMediaOwner.js'
import {applyVoiceAudioGate,holdOperationConfirmed} from '../utils/voiceMediaGate.js'

const API = 'onechat.calling.agent'
const LEASE_API = 'onechat.calling.reservations'

function createVoiceCall() {
  const active = ref(null)
  const busy = ref(false)
  const state = ref('idle')
  const muted = ref(false)
  const remote = shallowRef(null)
  const pending = ref(null)
  const pendingDeadline = ref(0)
  const holdBlocked=ref(false),holdError=ref(''),holdIntent=ref(null)
  let mediaClaim=null,mutation=0
  let pc, stream, controller, lease, pendingTimer
  let attempt = 0

  function cancelLease(item) {
    if (item?.token) return call(LEASE_API + '.cancel', { name: item.name, token: item.token }).catch(() => {})
    return Promise.resolve()
  }

  function release() {
    ++attempt; ++mutation
    holdBlocked.value=false;holdError.value='';holdIntent.value=null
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
    callMediaOwner.release(mediaClaim);mediaClaim=null
    remote.value = null
    active.value = null
    muted.value = false
    busy.value = false
    state.value = 'idle'
  }

  async function answer(row) {
    if (busy.value || active.value || row?.can_answer===false) return false
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) throw new Error('Microphone and WebRTC require a secure browser context.')
    mediaClaim=callMediaOwner.claim('whatsapp')
    if(!mediaClaim)throw new Error('Finish your current call first.')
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
      applyGate()
      state.value = 'negotiating'
      const iceServers = await call(API + '.ice_config')
      if (id !== attempt) return
      const peer = new RTCPeerConnection({ iceServers })
      pc = peer
      stream.getAudioTracks().forEach(track => peer.addTrack(track, stream))
      peer.ontrack = event => {
        if (id !== attempt) return
        remote.value = event.streams[0] || new MediaStream([event.track]);applyGate()
      }
      peer.onconnectionstatechange = () => {
        if (id !== attempt) return
        state.value = peer.connectionState
      }
      await peer.setLocalDescription(await peer.createOffer())
      const relayConfigured = iceServers.some(server => [server.urls].flat().some(url => typeof url === 'string' && /^turns?:/.test(url)))
      await gatherVoiceIce(peer, signal, { relayConfigured })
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
      if(id!==attempt)return false
      applyGate();return true
    } catch (err) {
      if (claimed && id === attempt) await call(API + '.command', { name: claimed, op: 'hangup' }).catch(() => {})
      if (id === attempt) { release(); throw err }
      // An explicitly cancelled or expired attempt cannot update a new call.
    } finally {
      if (id === attempt) busy.value = false
    }
  }

  function applyGate(){applyVoiceAudioGate(stream,remote.value,active.value,muted.value,holdBlocked.value)}
  function toggleMute() {
    if (!stream || !active.value) return
    muted.value = !muted.value
    applyGate()
  }
  async function control(op) {
    if (!active.value || busy.value) return
    const id=attempt,epoch=++mutation,name=active.value.name
    const isHold=op==='hold'||op==='resume'
    busy.value=true
    if(isHold){holdBlocked.value=true;holdIntent.value=op;holdError.value='';applyGate()}
    try {
      const result=await call(API+'.command',{name,op})
      if(id!==attempt||epoch!==mutation)return false
      if(op==='hangup'||['Completed','Missed','Rejected','Failed'].includes(result.status)){release();return true}
      active.value=result
      if(isHold){
        if(!holdOperationConfirmed(result,op)){
          holdError.value='Hold update was not confirmed. Audio remains paused.'
          return false
        }
        holdBlocked.value=false;holdIntent.value=null
      }
      applyGate();return true
    }catch(err){
      if(id===attempt&&epoch===mutation&&isHold)holdError.value='Hold update was not confirmed. Audio remains paused. Retry or explicitly resume.'
      throw err
    }finally{if(id===attempt&&epoch===mutation)busy.value=false}
  }
  async function transfer(destination, kind = "team") {
    if (!active.value || busy.value || !destination || !["team","agent"].includes(kind)) return false
    const id = attempt
    ++mutation
    busy.value = true
    try {
      await call(API + '.transfer', { name: active.value.name, ...(kind === 'agent' ? {target_user:destination} : {team:destination}) })
      if (id === attempt) {release();return true}
      return false
    } finally { if (id === attempt) busy.value = false }
  }
  async function heartbeat() {
    if (!active.value || busy.value) return
    const id = attempt,epoch=mutation
    const result = await call(API + '.heartbeat', { name: active.value.name })
    if (id !== attempt || epoch!==mutation || busy.value) return
    if (!['Connected', 'Held'].includes(result.status)) release()
    else {active.value=result;applyGate()}
  }
  return { active, busy, state, muted, remote, pending, pendingDeadline, holdBlocked, holdError, holdIntent, answer, toggleMute, control, transfer, heartbeat, release }
}

// One media session for the lifetime of the OneChat SPA, not per route.
let instance
export function useVoiceCall() {
  return instance || (instance = createVoiceCall())
}
