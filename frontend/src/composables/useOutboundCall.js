import { ref, shallowRef } from 'vue'
import { call } from 'frappe-ui'
import { gatherVoiceIce } from './voiceIce.js'
import { callMediaOwner } from '../utils/callMediaOwner.js'
import { applyVoiceAudioGate } from '../utils/voiceMediaGate.js'

const API='onechat.calling.outbound_attempts'
const TRANSFER='onechat.calling.outbound_attended'
const transferPending=row=>['offered','preparing','commit','abort'].includes(row?.attended_phase)
function randomHex(bytes){return Array.from(crypto.getRandomValues(new Uint8Array(bytes)),b=>b.toString(16).padStart(2,'0')).join('')}
const terminal=new Set(['Completed','Rejected','Failed','Expired','Unknown','Closing'])
function create(){
 const active=ref(null), busy=ref(false), remote=shallowRef(null), muted=ref(false), error=ref(''), connection=ref('idle')
 let transferReceiving=false,owner, pc, stream, token, name, controller, generation=0, timer,setupTimer, polling=false, started=0,mutation=0
 const commanding=ref(false),holdBlocked=ref(false)
 function gate(){
  applyVoiceAudioGate(stream,remote.value,active.value,muted.value,holdBlocked.value||!(active.value?.media_ready && pc?.connectionState==='connected'))
 }
 function reset(){
  ++generation;++mutation;transferReceiving=false;commanding.value=false;holdBlocked.value=false;clearInterval(timer);clearTimeout(setupTimer);timer=null
  controller?.abort();controller=null
  if(pc){pc.ontrack=null;pc.onconnectionstatechange=null;pc.close();pc=null}
  stream?.getTracks().forEach(t=>t.stop());stream=null
  remote.value=null;active.value=null;busy.value=false;muted.value=false;connection.value='idle';polling=false
  name=token=null;callMediaOwner.release(owner);owner=null
 }
 async function stop(){
  const key=name,claim=token,receiving=transferReceiving,pending=transferPending(active.value)
  reset()
  if(key&&claim)try{
   if(receiving||pending)await call(TRANSFER+'.cancel',{name:key,device_token:claim})
   else await call(API+'.hangup',{name:key,token:claim})
  }catch{}
 }
 async function poll(){
  if(!name||!token||polling||commanding.value)return
  const id=generation,key=name,claim=token,epoch=mutation
  polling=true
  try{
   if(transferReceiving){
    const result=await call(TRANSFER+'.poll',{name:key,device_token:claim})
    if(id!==generation||epoch!==mutation)return
    if(result?.status==='connected'&&result.call?.status==='Connected'&&result.call.media_ready===true){
     transferReceiving=false;clearTimeout(setupTimer);active.value=result.call;gate()
    }else if(result?.status!=='waiting'){error.value='Transfer was not completed.';reset()}
    return
   }
   let row=await call(API+'.status',{name:key,token:claim})
   if(id!==generation||epoch!==mutation)return
   active.value={...row,contact:active.value?.contact||row.contact};gate()
   if(terminal.has(row.status)){
    if(!['Completed','Rejected'].includes(row.status))error.value='Call ended or could not be confirmed.'
    reset()
   }else if(row.status==='Prepared'){
    row=await call(API+'.dial',{name:key,token:claim})
    if(id!==generation||epoch!==mutation)return
    active.value=row;gate()
   }
  }catch{
   if(id===generation&&epoch===mutation){error.value='Call state unavailable. Audio stopped.';await stop()}
  }finally{if(id===generation)polling=false}
 }
 async function start(contact,source=null){
  if(busy.value||active.value)return false
  if(!navigator.mediaDevices?.getUserMedia||!window.RTCPeerConnection||!globalThis.crypto?.getRandomValues)throw new Error('Secure microphone and WebRTC access are required.')
  if(source&&(!source.name||!source.token||!source.owner||source.contact===contact))return false
  owner=source?callMediaOwner.join(source.owner,'whatsapp'):callMediaOwner.claim('whatsapp')
  if(!owner)throw new Error('Finish your current call first.')
  const id=++generation,key=randomHex(16),claim=source?source.token:randomHex(32)
  name=key;token=claim;controller=new AbortController();const signal=controller.signal
  busy.value=true;error.value='';active.value={name:key,contact,status:'Reserved',media_ready:false}
  try{
   const row=await call(API+'.reserve',{contact_name:contact,attempt_key:key,token:claim,...(source?(source.kind==='internal'?{held_internal:source.name}:{held_inbound:source.name}):{})})
   if(id!==generation){await call(API+'.hangup',{name:key,token:claim}).catch(()=>{});return false}
   if(row.status!=='Reserved')throw new Error('Call reservation unavailable.')
   if(source&&source.kind!=='internal'&&row.account!==source.account)throw new Error('Workline changed during reservation.')
   active.value=row
   setupTimer=setTimeout(()=>{if(id===generation){error.value='Call setup expired.';void stop()}},45000)
   const media=await navigator.mediaDevices.getUserMedia({audio:true,video:false})
   if(id!==generation){media.getTracks().forEach(t=>t.stop());return false}
   stream=media;gate()
   const iceServers=await call('onechat.calling.agent.ice_config')
   if(id!==generation)return false
   pc=new RTCPeerConnection({iceServers});const peer=pc
   stream.getAudioTracks().forEach(t=>peer.addTrack(t,stream))
   peer.ontrack=e=>{if(id===generation){remote.value=e.streams[0]||new MediaStream([e.track]);gate()}}
   peer.onconnectionstatechange=()=>{if(id===generation){connection.value=peer.connectionState;gate();if(['failed','closed'].includes(peer.connectionState)){if(transferPending(active.value)){reset()}else void stop()}}}
   await peer.setLocalDescription(await peer.createOffer())
   const relayConfigured=iceServers.some(s=>[s.urls].flat().some(u=>typeof u==='string'&&/^turns?:/.test(u)))
   await gatherVoiceIce(peer,signal,{relayConfigured})
   if(id!==generation)return false
   const prepared=await call(API+'.prepare',{name:key,token:claim,sdp:peer.localDescription.sdp})
   if(id!==generation)return false
   if(!prepared.sdp||prepared.call?.status!=='Prepared')throw new Error('Media negotiation failed.')
   await peer.setRemoteDescription({type:'answer',sdp:prepared.sdp})
   if(id!==generation)return false
   clearTimeout(setupTimer);active.value=prepared.call;gate();started=Date.now()
   timer=setInterval(()=>{if(active.value?.status==='Prepared'&&Date.now()-started>45000){error.value='Call connection expired.';void stop()}else void poll()},2000)
   void poll()
   return true
  }catch(e){if(id===generation){await stop();throw e}return false}
  finally{if(id===generation)busy.value=false}
 }
 async function control(op){
  if(commanding.value||transferReceiving||transferPending(active.value)||!name||!token||!['Connected','Held'].includes(active.value?.status)||!['hold','resume'].includes(op))return
  const id=generation,epoch=++mutation,key=name,claim=token
  commanding.value=true;error.value='';holdBlocked.value=true;gate()
  try{
   const row=await call(API+'.command',{name:key,token:claim,op})
   if(id!==generation||epoch!==mutation)return
   active.value=row
   if(terminal.has(row.status)){error.value='Call control could not be confirmed.';reset();return}
   const confirmed=op==='hold'?row.status==='Held':row.status==='Connected'&&row.media_ready===true
   if(!confirmed){error.value='Call control could not be confirmed. Audio paused.';await stop();return}
   holdBlocked.value=false;gate();return true
  }catch{
   if(id===generation){
    // Do not end a held customer merely because a second leg prevents
    // resume. Keep audio blocked until an explicit successful retry.
    error.value='Call control could not be confirmed. Audio paused.'
    holdBlocked.value=true;gate()
   }
   return false
  }
  finally{if(id===generation)commanding.value=false}
 }
 async function beginAttended(consultation){
  if(active.value?.status!=='Held'||!active.value.attended_enabled||transferPending(active.value)||!token||busy.value||commanding.value)return false
  const id=generation
  try{
   const r=await call(TRANSFER+'.start',{name,consultation,device_token:token})
   if(id===generation&&r?.phase){active.value={...active.value,attended_phase:r.phase};return true}
  }catch{if(id===generation)error.value='Transfer could not be started.'}
  return false
 }
 async function cancelAttended(){
  if(!name||!token||!transferPending(active.value))return
  try{await call(TRANSFER+'.cancel',{name,device_token:token});await poll()}catch{error.value='Transfer cancellation not confirmed.'}
 }
 async function acceptAttended(row,source){
  if(active.value||busy.value||!row?.name||!source?.name||!source?.owner||!source?.token)return false
  owner=callMediaOwner.join(source.owner,'whatsapp')
  if(!owner)return false
  const id=++generation,key=row.name,claim=source.token
  name=key;token=claim;transferReceiving=true;busy.value=true;error.value=''
  controller=new AbortController();const signal=controller.signal
  active.value={name:key,status:'Connecting',media_ready:false}
  try{
   const reservation=await call(TRANSFER+'.reserve',{name:key,device_token:claim})
   if(id!==generation){await call(TRANSFER+'.cancel',{name:key,device_token:claim}).catch(()=>{});return false}
   if(!reservation?.seconds)throw Error('Transfer expired.')
   setupTimer=setTimeout(()=>{if(id===generation){error.value='Transfer expired.';void stop()}},Math.min(reservation.seconds,75)*1000)
   const audio=await navigator.mediaDevices.getUserMedia({audio:true,video:false})
   if(id!==generation){audio.getTracks().forEach(t=>t.stop());return false}
   stream=audio;gate()
   const iceServers=await call('onechat.calling.internal_signal.ice_config',{name:source.name,token:claim})
   if(id!==generation)return false
   if(!iceServers?.some(s=>s.credential))throw Error('Media relay is unavailable.')
   pc=new RTCPeerConnection({iceServers,iceTransportPolicy:'relay'});const peer=pc
   stream.getAudioTracks().forEach(t=>peer.addTrack(t,stream))
   peer.ontrack=e=>{if(id===generation){remote.value=e.streams[0]||new MediaStream([e.track]);gate()}}
   peer.onconnectionstatechange=()=>{if(id===generation){connection.value=peer.connectionState;gate();if(['failed','closed'].includes(peer.connectionState))void stop()}}
   await peer.setLocalDescription(await peer.createOffer())
   await gatherVoiceIce(peer,signal,{relayConfigured:true})
   if(id!==generation)return false
   if(!/^a=candidate:.* typ relay(?: |\r?$)/m.test(peer.localDescription?.sdp||''))throw Error('Relay candidate unavailable.')
   const response=await call(TRANSFER+'.offer',{name:key,device_token:claim,sdp:peer.localDescription.sdp})
   if(id!==generation)return false
   if(!response?.sdp)throw Error('Transfer media unavailable.')
   await peer.setRemoteDescription({type:'answer',sdp:response.sdp})
   if(id!==generation)return false
   timer=setInterval(()=>void poll(),2000);void poll()
   return true
  }catch(e){if(id===generation){error.value=e?.message||'Transfer not confirmed.';await stop()}return false}
  finally{if(id===generation)busy.value=false}
 }
 function heldSource(){
  if(transferPending(active.value)||transferReceiving||holdBlocked.value||active.value?.status!=='Held'||connection.value!=='connected'||!owner||!token||!name||!callMediaOwner.owns(owner))return null
  return {name,token,owner}
 }
 function toggleMute(){muted.value=!muted.value;gate()}
 return {active,busy,remote,muted,error,connection,commanding,holdBlocked,start,stop,control,heldSource,toggleMute,beginAttended,cancelAttended,acceptAttended}
}
let instance
export function useOutboundCall(){return instance||(instance=create())}
