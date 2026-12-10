import {ref,shallowRef} from 'vue'
import {call} from 'frappe-ui'
import {callMediaOwner} from '@/utils/callMediaOwner'
import {nonce} from '@/utils/internalConversation'
import {browserVoiceSupport,relayCandidate} from '@/utils/internalCallReadiness'
import {audioConstraints} from '@/utils/internalMediaControls'
import {gatherVoiceIce} from './voiceIce'
import {conferenceAudioGate} from '@/utils/conferenceAudio'
import {callError,isCallConflict} from '@/utils/internalCallRetry'
import {sameSnapshot} from '@/utils/stableRefresh'

const API='onechat.calling.conference.'
let instance
function create(){
 const enabled=ref(false),active=ref(null),incoming=ref(null),busy=ref(false),blocked=ref(true),remote=shallowRef(null),error=ref('')
 let stream=null,peer=null,controller=null,device=null,owner=null,generation=0,polling=false,refreshing=false,lastOk=0,localMute=false
 const rpc=(method,args={})=>call(API+method,args)
 async function request(method,args,g=generation){
  // Retry only explicit DB transaction conflicts. Each of these operations
  // has stable room/device/nonce/revision identity, not a second invitation.
  for(let i=0;;i++){
   if(g!==generation)throw Error('Call cancelled')
   try{return await rpc(method,args)}
   catch(e){if(!isCallConflict(e)||i>=2||g!==generation)throw e;await new Promise(r=>setTimeout(r,100+150*i))}
  }
 }
 function gate(){conferenceAudioGate(stream,remote.value,active.value?{...active.value,muted:active.value.muted||localMute}:null,blocked.value)}
 function cleanup(){
  ++generation;controller?.abort();controller=null
  if(peer){peer.ontrack=null;peer.close()}peer=null
  stream?.getTracks().forEach(t=>t.stop());stream=null
  remote.value=null;callMediaOwner.release(owner);owner=null;device=null
  active.value=null;busy.value=false;blocked.value=true;polling=false;lastOk=0;localMute=false
 }
 async function status(){
  try{enabled.value=(await rpc('status')).enabled===true}catch{enabled.value=false}
  if(!enabled.value){incoming.value=null;if(active.value)await leave()}
 }
 async function refresh(){
  if(!enabled.value||active.value||busy.value||refreshing)return
  refreshing=true
  const g=generation
  try{const result=await rpc('incoming')
   if(g===generation&&!active.value&&!busy.value){const row=result?.rows?.[0]||null;if(!sameSnapshot(incoming.value,row))incoming.value=row}
  }catch{if(g===generation)incoming.value=null}
  finally{refreshing=false}
 }
 async function init(g){
  if(!browserVoiceSupport())throw Error('Secure microphone access is required.')
  controller=new AbortController()
  const signal=controller.signal
  const audio=await navigator.mediaDevices.getUserMedia(audioConstraints(''))
  if(g!==generation||signal.aborted){audio.getTracks().forEach(t=>t.stop());throw Error('Call cancelled')}
  stream=audio;gate()
  const iceServers=await request('ice_config',{name:active.value.name,token:device},g)
  if(g!==generation)throw Error('Call cancelled')
  if(!Array.isArray(iceServers)||!iceServers.some(s=>s.credential))throw Error('Conference relay is unavailable.')
  const pc=new RTCPeerConnection({iceServers,iceTransportPolicy:'relay'})
  peer=pc
  stream.getAudioTracks().forEach(t=>pc.addTrack(t,stream))
  pc.ontrack=e=>{if(g===generation){remote.value=e.streams[0]||new MediaStream([e.track]);gate()}}
  await pc.setLocalDescription(await pc.createOffer())
  await gatherVoiceIce(pc,signal,{relayConfigured:true})
  if(g!==generation)throw Error('Call cancelled')
  if(!relayCandidate(pc.localDescription?.sdp))throw Error('No relay candidate available.')
  const answer=await request('offer',{name:active.value.name,token:device,sdp:pc.localDescription.sdp},g)
  if(g!==generation)throw Error('Call cancelled')
  if(!answer?.sdp)throw Error('Conference negotiation was not confirmed.')
  await pc.setRemoteDescription({type:'answer',sdp:answer.sdp})
  if(g!==generation)throw Error('Call cancelled')
  lastOk=Date.now()
 }
 async function begin(method,args){
  if(!enabled.value||busy.value||active.value)return false
  owner=callMediaOwner.claim('conference')
  if(!owner){error.value='Finish your current call first.';return false}
  const g=++generation,claim=nonce()+nonce()
  device=claim;busy.value=true;blocked.value=true;error.value=''
  try{
   const row=await request(method,{...args,token:claim},g)
   if(g!==generation){if(row?.name)rpc('leave',{name:row.name,token:claim}).catch(()=>{});return false}
   if(!row?.name||row.status!=='Connecting')throw Error('Conference is no longer available.')
   active.value=row;incoming.value=null;lastOk=Date.now()
   await init(g)
   return true
  }catch(e){
   if(g===generation){error.value=callError(e,'Could not connect to conference.');await leave()}
   return false
  }finally{if(g===generation)busy.value=false}
 }
 // Atomically transfer local ownership; no new microphone, SDP or peer.
 function adopt(row,source){
  if(active.value||busy.value||!row?.name||row.status!=='Connected'||row.room_status!=='Open'||!source?.peer||!source.stream||!source.device)return false
  const next=callMediaOwner.promote(source.owner)
  if(!next)return false
  const g=++generation
  owner=next;device=source.device;peer=source.peer;stream=source.stream;remote.value=source.remote
  controller=source.controller;localMute=!!source.muted
  enabled.value=true;active.value={...row,muted:row.muted||localMute};incoming.value=null;lastOk=Date.now();blocked.value=false
  peer.ontrack=e=>{if(g===generation){remote.value=e.streams[0]||new MediaStream([e.track]);gate()}}
  gate()
  if(localMute)void command('mute')
  return true
 }
 function start(thread,participants){return begin('start',{thread,participants,nonce:nonce()})}
 function startFromDirectory(participants){return begin('start_from_directory',{participants,nonce:nonce()})}
 function accept(){return incoming.value?begin('accept',{name:incoming.value.name}):false}
 async function decline(){
  if(!incoming.value||busy.value)return
  const key=incoming.value.name;busy.value=true;error.value=''
  try{await request('decline',{name:key});if(incoming.value?.name===key)incoming.value=null}
  catch(e){error.value=callError(e,'Could not decline conference.')}
  finally{busy.value=false}
 }
 async function leave(){
  const row=active.value,claim=device
  cleanup();incoming.value=null
  if(row&&claim)try{await rpc('leave',{name:row.name,token:claim})}catch{}
 }
 async function poll(){
  if(!active.value||busy.value||polling)return
  const g=generation;polling=true
  try{
   if(Date.now()-lastOk>25000||peer?.connectionState==='failed')throw Error('Conference connection lost.')
   const result=await request('poll',{name:active.value.name,token:device},g)
   if(g!==generation)return
   if(!['Connecting','Connected'].includes(result?.status)||result?.room_status!=='Open'){error.value='Conference ended.';await leave();return}
   lastOk=Date.now()
   if(!sameSnapshot(active.value,result))active.value=localMute?{...result,muted:true}:result
   if(!busy.value)blocked.value=false;gate()
  }catch(e){
   if(g===generation){blocked.value=true;gate();if(Date.now()-lastOk>12000||peer?.connectionState==='failed'){error.value=callError(e,'Conference connection lost.');await leave()}}
  }finally{if(g===generation)polling=false}
 }
 async function waitForPoll(g){
  const deadline=Date.now()+10000
  while(polling&&g===generation&&Date.now()<deadline)await new Promise(r=>setTimeout(r,50))
  return !polling&&g===generation
 }
 async function command(action){
  const g=generation
  if(active.value?.status!=='Connected'||busy.value)return false
  busy.value=true;blocked.value=true;gate();error.value=''
  try{
   if(!await waitForPoll(g)||active.value?.status!=='Connected')throw Error('Media state is not confirmed.')
   const row=active.value
   const next=await request('command',{name:row.name,token:device,action,revision:row.revision+1},g)
   if(g!==generation)return false
   if(next?.status==='Conflict'){error.value='Call state changed; checking media.';return false}
   if(next?.status!=='Connected'){error.value='Conference ended.';await leave();return false}
   if(action==="mute"||action==="unmute")localMute=next.muted===true
   active.value=next;lastOk=Date.now();blocked.value=false;gate();return true
  }catch(e){if(g===generation)error.value=callError(e,'Audio state not confirmed. Audio remains paused.');return false}
  finally{if(g===generation)busy.value=false}
 }
 async function roster(){
  const row=active.value,g=generation
  if(!row?.host||row.status!=='Connected')return []
  const result=await request('roster',{name:row.name,token:device},g)
  return g===generation?(result?.rows||[]):[]
 }
 async function invite(target){
  const row=active.value,g=generation
  if(!row?.host||busy.value)return false
  busy.value=true;error.value=''
  try{const result=await request('invite',{name:row.name,token:device,target},g)
   if(g===generation){if(result?.status!=='Connected')throw Error('Conference is no longer available.');active.value=result;return true}
  }catch(e){if(g===generation)error.value=callError(e,'Could not invite participant.')}
  finally{if(g===generation)busy.value=false}
  return false
 }
 async function remove(target){
  const row=active.value,g=generation
  if(!row?.host||busy.value)return
  busy.value=true;error.value=''
  try{const result=await request('remove',{name:row.name,token:device,target},g)
   if(g===generation&&result?.conference){active.value=result.conference;if(!result.ok)error.value='Removal is awaiting media confirmation.'}
  }catch(e){if(g===generation)error.value=callError(e,'Could not remove participant.')}
  finally{if(g===generation)busy.value=false}
 }
 async function accessChanged(){
  if(active.value){blocked.value=true;gate();await poll()}
  else{await status();await refresh()}
 }
 return {enabled,active,incoming,busy,blocked,remote,error,adopt,status,refresh,start,startFromDirectory,accept,decline,leave,poll,command,roster,invite,remove,cleanup,accessChanged}
}
export function useConferenceCall(){return instance||(instance=create())}
