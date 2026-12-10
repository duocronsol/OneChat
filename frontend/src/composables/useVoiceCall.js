import { ref, shallowRef, computed } from 'vue'
import { call } from 'frappe-ui'
import { gatherVoiceIce } from './voiceIce.js'
import {callMediaOwner} from '../utils/callMediaOwner.js'
import {applyVoiceAudioGate,holdOperationConfirmed} from '../utils/voiceMediaGate.js'
import {createInboundWorkspace} from '../utils/inboundWorkspace.js'
import {awaitMobileCandidate} from '../utils/mobileCandidate.js'

const API = 'onechat.calling.agent'
const LEASE_API = 'onechat.calling.reservations'
const MOBILE_API = 'onechat.calling.mobile_browser'
const RETURN_API = 'onechat.calling.mobile_return'
const MOVE_API = 'onechat.calling.mobile_move'
const ATTENDED_API = 'onechat.calling.attended'

function createVoiceCall(shared,slot) {
  const active = ref(null)
  const busy = ref(false)
  const state = ref('idle')
  const muted = ref(false)
  const moving=ref(false)
  const remote = shallowRef(null)
  const pending = ref(null)
  const pendingDeadline = ref(0)
  const holdBlocked=ref(false),holdError=ref(''),holdIntent=ref(null)
  let mediaClaim=null,mutation=0
  let pc, stream, controller, lease, pendingTimer
  let attempt = 0

  function cancelLease(item) {
    if (item?.token) return (item.mobile?call((item.attended?ATTENDED_API:item.returning?RETURN_API:MOBILE_API)+'.cancel',{name:item.name,device_token:item.token}):call(LEASE_API + '.cancel', { name: item.name, token: item.token })).catch(() => {})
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
    shared.release(slot,mediaClaim);mediaClaim=null
    remote.value = null
    active.value = null
    muted.value = false
    busy.value = false
    state.value = 'idle'
    moving.value=false
  }

  async function answer(row,heldName=null) {
    if (busy.value || active.value || (!heldName && row?.can_answer===false)) return false
    if (!navigator.mediaDevices?.getUserMedia || !window.RTCPeerConnection) throw new Error('Microphone and WebRTC require a secure browser context.')
    mediaClaim=shared.claim(slot,heldName)
    if(!mediaClaim)throw new Error('Finish your current call first.')
    const id = ++attempt,deviceToken=mediaClaim.token
    const returning=row?.handoff_return===true&&!heldName
    const attended=row?.attended_offer===true&&heldName?.kind==='internal'
    const mobile=attended||((returning||row?.mobile_offer===true)&&!heldName)
    const mobileAPI=attended?ATTENDED_API:returning?RETURN_API:MOBILE_API
    const heldArgs=heldName?{held_name:typeof heldName==='object'?heldName.name:heldName,held_transport:typeof heldName==='object'?(heldName.kind==='internal'?'internal':'outbound'):'inbound'}:{}
    let claimed = ''
    busy.value = true
    state.value = 'reserving'
    pending.value = row
    controller = new AbortController()
    const signal = controller.signal
    try {
      const reserved = mobile?{...(await call(mobileAPI+'.reserve',{name:row.name,device_token:deviceToken})),required:true,token:deviceToken}:await call(LEASE_API + '.reserve', { name: row.name, ...heldArgs,...(heldName?{device_token:deviceToken}:{}) })
      if (id !== attempt) {
        await cancelLease({ name: row.name, token: reserved.token,mobile,returning,attended })
        return
      }
      if (reserved.required && (!reserved.token || reserved.seconds <= 0)) {
        await cancelLease({ name: row.name, token: reserved.token,mobile,returning,attended })
        throw new Error('Call reservation expired.')
      }
      lease = reserved.required ? { name: row.name, token: reserved.token,mobile,returning,attended } : null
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
        state.value = peer.connectionState;applyGate()
        if(['failed','closed'].includes(peer.connectionState)&&active.value){const name=active.value.name;release();void call(API+'.command',{name,op:'hangup',device_token:deviceToken}).catch(()=>{})}
      }
      await peer.setLocalDescription(await peer.createOffer())
      const relayConfigured = iceServers.some(server => [server.urls].flat().some(url => typeof url === 'string' && /^turns?:/.test(url)))
      await gatherVoiceIce(peer, signal, { relayConfigured })
      if (id !== attempt) return
      if(mobile){
        state.value='connecting'
        const response=await call(mobileAPI+'.offer',{name:row.name,device_token:deviceToken,sdp:peer.localDescription.sdp})
        if(id!==attempt)return false
        if(!response?.sdp)throw new Error('No remote media answer')
        await peer.setRemoteDescription({type:'answer',sdp:response.sdp})
        const connected=await awaitMobileCandidate({
          poll:()=>call(mobileAPI+'.poll',{name:row.name,device_token:deviceToken}),
          alive:()=>id===attempt&&!signal.aborted,
          deadline:pendingDeadline.value
        })
        if(id!==attempt)return false
        if(!connected){release();return false}
        claimed=row.name
        clearTimeout(pendingTimer)
        lease=null;pending.value=null;pendingDeadline.value=0;active.value=connected
        applyGate();return true
      }
      // The server now owns the claim under its row lock. Do not cancel the
      // lease timer during the final RPC and accidentally abandon a live claim.
      clearTimeout(pendingTimer)
      state.value = 'connecting'
      const result = await call(API + '.answer', { name: row.name, sdp: peer.localDescription.sdp, reservation_token: lease?.token,device_token:deviceToken,...heldArgs })
      if (result.error) throw new Error(result.error)
      if(result.call?.status!=='Connected')throw new Error('Call connection not confirmed.')
      claimed=row.name
      if (!result.sdp) throw new Error('No remote media answer')
      if (id !== attempt) {
        await call(API + '.command', { name: row.name, op: 'hangup',device_token:deviceToken }).catch(() => {})
        return
      }
      lease = null
      pending.value = null
      pendingDeadline.value = 0
      active.value = result.call
      await peer.setRemoteDescription({ type: 'answer', sdp: result.sdp })
      if(id!==attempt)return false
      applyGate();return true
    } catch (err) {
      if (claimed && id === attempt) await call(API + '.command', { name: claimed, op: 'hangup',device_token:deviceToken }).catch(() => {})
      if (id === attempt) { release(); throw err }
      // An explicitly cancelled or expired attempt cannot update a new call.
    } finally {
      if (id === attempt) busy.value = false
    }
  }

  function applyGate(){applyVoiceAudioGate(stream,remote.value,active.value,muted.value,holdBlocked.value||!shared.foreground(slot)||pc?.connectionState!=='connected')}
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
    if(op==='hangup'){holdBlocked.value=true;applyGate()}
    if(isHold){holdBlocked.value=true;holdIntent.value=op;holdError.value='';applyGate()}
    try {
      const result=await call(API+'.command',{name,op,device_token:mediaClaim?.token})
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
    holdBlocked.value=true;applyGate()
    try {
      await call(API + '.transfer', { name: active.value.name,device_token:mediaClaim?.token, ...(kind === 'agent' ? {target_user:destination} : {team:destination}) })
      if (id === attempt) {release();return true}
      return false
    } catch(e){if(id===attempt){holdIntent.value='resume';holdError.value='Transfer not confirmed. Audio paused.'}throw e}
    finally { if (id === attempt) busy.value = false }
  }
  async function moveHandset(){
    if(busy.value||moving.value||!active.value?.can_move_handset||active.value.status!=='Connected'||holdBlocked.value)return false
    const id=attempt,name=active.value.name,token=mediaClaim?.token
    if(!token)return false
    busy.value=true;moving.value=true
    try{
      const result=await call(MOVE_API+'.start',{name,device_token:token})
      const deadline=Date.now()+Math.min(60,Number(result.seconds||45)+10)*1000
      while(id===attempt&&Date.now()<deadline){
        const response=await call(MOVE_API+'.poll',{name,device_token:token})
        if(id!==attempt)return false
        if(response.status==='handset'){release();return true}
        if(response.status==='browser')return false
        if(response.status==='ended'){release();return false}
        await new Promise(resolve=>setTimeout(resolve,500))
      }
      return false
    }finally{if(id===attempt){moving.value=false;busy.value=false}}
  }
  async function cancelMove(){
    if(!moving.value||!active.value||!mediaClaim?.token)return false
    await call(MOVE_API+'.cancel',{name:active.value.name,device_token:mediaClaim.token})
    return true
  }
  async function beginAttended(consultation){
    if(!active.value||active.value.status!=='Held'||!active.value.attended_enabled||!mediaClaim?.token||busy.value)return false
    const result=await call(ATTENDED_API+'.start',{name:active.value.name,consultation,device_token:mediaClaim.token})
    if(active.value&&result?.phase)active.value={...active.value,attended_phase:result.phase}
    return !!result?.phase
  }
  async function cancelAttended(){
    if(!active.value||!mediaClaim?.token)return false
    await call(ATTENDED_API+'.cancel',{name:active.value.name,device_token:mediaClaim.token})
    return true
  }
  async function heartbeat() {
    if (!active.value || busy.value) return
    const id = attempt,epoch=mutation
    let result
    try {result=await call(API + '.heartbeat', { name: active.value.name,device_token:mediaClaim?.token })}
    catch(e){if(id===attempt&&epoch===mutation){holdBlocked.value=true;holdError.value='Call state unavailable. Audio paused.';holdIntent.value='resume';applyGate()}throw e}
    if (id !== attempt || epoch!==mutation || busy.value) return
    if (!['Connected', 'Held'].includes(result.status)) release()
    else {active.value=result;applyGate()}
  }
  return { active, busy, state, muted, moving, moveHandset, cancelMove, beginAttended,cancelAttended, remote, pending, pendingDeadline, holdBlocked, holdError, holdIntent, answer, toggleMute, control, transfer, heartbeat, release,applyGate }
}

let instance
export function useVoiceCall(){
  return instance||(instance=createInboundWorkspace({
    ref,computed,createLeg:createVoiceCall,
    claimMedia:kind=>callMediaOwner.claim(kind),joinMedia:parent=>callMediaOwner.join(parent,'whatsapp'),soleOwner:claim=>callMediaOwner.owns(claim)&&callMediaOwner.count()===1,releaseMedia:claim=>callMediaOwner.release(claim),
    makeToken:()=>globalThis.crypto?.getRandomValues?Array.from(crypto.getRandomValues(new Uint8Array(32)),b=>b.toString(16).padStart(2,'0')).join(''):null
  }))
}
