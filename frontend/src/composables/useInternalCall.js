// One authenticated browser-owned pilot call across routes. No persisted SDP.
import {computed,ref,shallowRef} from 'vue'
import {call} from 'frappe-ui'
import {gatherVoiceIce} from './voiceIce'
import {useVoiceCall} from './useVoiceCall'
import {callMediaOwner} from '@/utils/callMediaOwner'
import {nonce} from '@/utils/internalConversation'
import {audioConstraints,audioDevices,replaceMicrophone,inboundAudioStats,audioQualitySample} from '@/utils/internalMediaControls'
import {relayCandidate,readinessLabel,browserVoiceSupport} from '@/utils/internalCallReadiness'
import {holdPaused,applyAudioGate,mergeHold} from '@/utils/internalHold'
import {retryCallRequest,callError} from '@/utils/internalCallRetry'
import {sameSnapshot,accessFailure} from '@/utils/stableRefresh'
const API='onechat.calling.internal_signal.'
const activeStatus=new Set(['Ringing','Connecting','Connected'])
function token(){return nonce()+nonce()}
let instance
function create(){
  const enabled=ref(false),reason=ref('unavailable'),checking=ref(false),active=ref(null),incoming=ref(null),busy=ref(false),muted=ref(false),remote=shallowRef(null),error=ref('')
  const microphones=ref([]),microphone=ref(''),switching=ref(false),mediaError=ref(''),elapsed=ref(0)
  const speakers=ref([]),quality=ref(null)
  const holdBusy=ref(false),holdBlocked=ref(false),holdError=ref(''),holdIntent=ref(null)
  const held=computed(()=>holdPaused(active.value,holdBlocked.value))
  const selfHeld=computed(()=>!!(active.value?.self_held||holdBlocked.value))
  let connectedSince=0,deviceEpoch=0,lastSample=0,previousStats=null,statsPending=false
  let mediaClaim=null
  let device,peer,stream,controller,generation=0,polling=false,refreshing=false,lastOk=0,offerSent=false,answerSent=false,disconnectedAt=0
  const external=useVoiceCall()
  const rpc=(method,args={})=>{const g=generation;return retryCallRequest((m,a)=>call(API+m,a),method,args,{current:()=>g===generation})}
  function cleanup(){
    ++generation;controller?.abort();controller=null
    if(peer){peer.ontrack=null;peer.close()}peer=null
    stream?.getTracks().forEach(t=>t.stop());stream=null;callMediaOwner.release(mediaClaim);mediaClaim=null;remote.value=null
    active.value=null;incoming.value=null;device=null;busy.value=false;muted.value=false;offerSent=false;answerSent=false;lastOk=0;disconnectedAt=0
    microphones.value=[];microphone.value='';switching.value=false;mediaError.value='';elapsed.value=0;connectedSince=0;speakers.value=[];quality.value=null;previousStats=null;lastSample=0;statsPending=false;deviceEpoch++;holdBusy.value=false;holdBlocked.value=false;holdError.value='';holdIntent.value=null
  }
  let statusEpoch=0,lastIncomingOk=0
  async function status(silent=false){
    const g=generation,request=++statusEpoch;if(!silent)checking.value=true
    try{const r=await rpc('status');if(g===generation&&request===statusEpoch){enabled.value=!!r.enabled;reason.value=r.reason||(r.enabled?'ready':'unavailable');return true}return false}
    catch(e){if(g===generation&&request===statusEpoch&&(!silent||accessFailure(e))){enabled.value=false;reason.value='unavailable';return true}return false}
    finally{if(request===statusEpoch)checking.value=false}
  }
  async function revoke(){cleanup();enabled.value=false;await status();if(enabled.value)await refresh()}
  async function refresh(){
    if(!enabled.value||active.value||busy.value||refreshing)return
    const g=generation;refreshing=true
    try{const r=await rpc('incoming');if(g===generation&&enabled.value&&!active.value&&!busy.value){const next=r.rows?.[0]||null;lastIncomingOk=Date.now();if(!sameSnapshot(incoming.value,next))incoming.value=next}}catch(e){if(g===generation&&(accessFailure(e)||Date.now()-lastIncomingOk>10000))incoming.value=null}finally{refreshing=false}
  }
  async function initPeer(g){
    controller=new AbortController()
    const signal=controller.signal
    if(!browserVoiceSupport())throw new Error('Secure microphone access is required.')
    const audio=await navigator.mediaDevices.getUserMedia(audioConstraints(''))
    if(g!==generation||signal.aborted){audio.getTracks().forEach(t=>t.stop());throw new Error('Call cancelled')}
    stream=audio
    microphone.value=audio.getAudioTracks()[0]?.getSettings?.().deviceId||''
    void refreshDevices()
    const iceServers=await rpc('ice_config',{name:active.value.name,token:device})
    if(g!==generation||signal.aborted)throw new Error('Call cancelled')
    if(!iceServers.some(s=>s.credential))throw new Error('Internal media relay is unavailable.')
    const pc=new RTCPeerConnection({iceServers,iceTransportPolicy:'relay'})
    peer=pc
    stream.getAudioTracks().forEach(t=>pc.addTrack(t,stream))
    pc.ontrack=e=>{if(g===generation){remote.value=e.streams[0]||new MediaStream([e.track]);applyGate()}}
    return pc
  }
  async function refreshDevices(){
    const g=generation,request=++deviceEpoch
    if(!stream||!navigator.mediaDevices?.enumerateDevices)return
    try{const rows=await navigator.mediaDevices.enumerateDevices()
      if(g===generation&&request===deviceEpoch&&stream){microphones.value=audioDevices(rows,'audioinput');speakers.value=audioDevices(rows,'audiooutput')}
    }catch{}
  }
  async function selectMicrophone(id){
    if(!stream||!peer||switching.value||active.value?.status!=='Connected'||!microphones.value.some(d=>d.id===id))return
    const g=generation,p=peer,s=stream
    switching.value=true;mediaError.value=''
    try{await replaceMicrophone({mediaDevices:navigator.mediaDevices,peer:p,stream:s,deviceId:id,
      muted:()=>muted.value||held.value,isCurrent:()=>g===generation&&peer===p&&stream===s})
      if(g===generation){microphone.value=id;void refreshDevices()}
    }catch{if(g===generation)mediaError.value='Could not switch microphone. Check your device and try again.'}
    finally{if(g===generation)switching.value=false}
  }
  async function describe(kind,g){
    const pc=peer
    await pc.setLocalDescription(await (kind==='offer'?pc.createOffer():pc.createAnswer()))
    await gatherVoiceIce(pc,controller.signal,{relayConfigured:true})
    if(g!==generation)throw new Error('Call cancelled')
    if(!relayCandidate(pc.localDescription?.sdp))throw new Error('No relay candidate available.')
    await rpc('put_description',{name:active.value.name,token:device,kind,sdp:pc.localDescription.sdp})
    if(g!==generation)return
    if(kind==='offer')offerSent=true;else answerSent=true
  }
  async function finish(op){
    const row=active.value,claim=device
    cleanup()
    if(row&&claim)try{await rpc('action',{name:row.name,token:claim,op})}catch{}
  }
  function endOp(row){return row.status==='Ringing'?(row.role==='caller'?'cancel':'reject'):'hangup'}
  async function start(extension){
    if(!enabled.value){error.value=readinessLabel(reason.value);return}
    if(active.value||busy.value||external.active.value||external.busy.value)return
    mediaClaim=callMediaOwner.claim('internal');if(!mediaClaim){error.value='Finish your current call first.';return}
    const g=++generation;busy.value=true;error.value='';device=token()
    const claim=device
    try{
      const row=await rpc('start',{extension,nonce:nonce(),token:claim})
      if(g!==generation){if(activeStatus.has(row.status))rpc('action',{name:row.name,token:claim,op:endOp(row)}).catch(()=>{});return}
      if(!activeStatus.has(row.status))throw new Error('Call is no longer available.')
      active.value=row;incoming.value=null;lastOk=Date.now()
      await initPeer(g);await describe('offer',g)
    }catch(e){if(g===generation){error.value=callError(e,'Cannot start call. Please try again.');if(active.value)await finish(endOp(active.value));else cleanup()}}
    finally{if(g===generation)busy.value=false}
  }
  async function accept(){
    if(!incoming.value||busy.value||active.value||external.active.value||external.busy.value)return
    mediaClaim=callMediaOwner.claim('internal');if(!mediaClaim){error.value='Finish your current call first.';return}
    const row=incoming.value,g=++generation;busy.value=true;device=token();const claim=device;error.value=''
    try{
      const result=await rpc('action',{name:row.name,token:claim,op:'accept'})
      if(g!==generation){if(activeStatus.has(result.status))rpc('action',{name:result.name,token:claim,op:endOp(result)}).catch(()=>{});return}
      incoming.value=null
      if(result.status!=='Connecting')throw new Error('Call is no longer available.')
      active.value=result;lastOk=Date.now();await initPeer(g)
    }catch(e){if(g===generation){error.value=callError(e,'Cannot answer call. Please try again.');if(active.value)await finish(endOp(active.value));else cleanup()}}
    finally{if(g===generation)busy.value=false}
  }
  async function reject(){
    const row=incoming.value
    if(!row||busy.value)return
    const g=generation;busy.value=true
    try{await rpc('action',{name:row.name,token:token(),op:'reject'});if(g===generation)incoming.value=null}catch(e){if(g===generation)error.value=callError(e,'Call action failed. Please try again.')}finally{if(g===generation)busy.value=false}
  }
  async function sampleQuality(){
    if(!peer||statsPending||active.value?.status!=='Connected'||Date.now()-lastSample<5000)return
    const p=peer,g=generation;statsPending=true;lastSample=Date.now()
    try{const report=await p.getStats()
      if(g!==generation||peer!==p)return
      const next=inboundAudioStats(report)
      quality.value=audioQualitySample(previousStats,next);previousStats=next
    }catch{if(g===generation){quality.value=null;previousStats=null}}
    finally{if(g===generation)statsPending=false}
  }
  async function tick(){
    if(!active.value)return
    if(connectedSince)elapsed.value=Math.floor((Date.now()-connectedSince)/1000)
    void sampleQuality()
    const g=generation
    if(busy.value||holdBusy.value)return
    if(Date.now()-lastOk>25000){error.value='Call connection lost';await finish(endOp(active.value));return}
    // Do not race ICE/offer setup or a hold mutation from this same browser.
    // Other participants may still write, so RPCs also retry explicit conflicts.
    if(polling||busy.value||holdBusy.value)return
    polling=true
    try{
      const p=peer
      const report=!!(p?.connectionState==='connected'&&remote.value?.getAudioTracks().some(t=>t.readyState==='live')&&p.remoteDescription)
      const r=await rpc('poll',{name:active.value.name,token:device,media:report?1:0})
      if(g!==generation)return
      lastOk=Date.now()
      if(!activeStatus.has(r.status)){cleanup();return}
      const {description,...row}=r;const next=mergeHold(active.value,row);if(!sameSnapshot(active.value,next))active.value=next;applyGate()
      if(row.status==='Connected'&&!connectedSince)connectedSince=Date.now()
      if(p&&r.status==='Connecting'&&description&&!p.remoteDescription){
        if(row.role==='caller'&&!offerSent)return
        await p.setRemoteDescription({type:row.role==='caller'?'answer':'offer',sdp:description})
        if(row.role==='callee'&&!answerSent)await describe('answer',g)
      }
      if(p?.connectionState==='disconnected'){disconnectedAt ||= Date.now()}else disconnectedAt=0
      if((p?.connectionState==='failed'||(disconnectedAt&&Date.now()-disconnectedAt>15000))&&g===generation){error.value='Media connection failed';await finish(endOp(active.value))}
    }catch(e){if(g===generation&&Date.now()-lastOk>12000){error.value=callError(e,'Call connection lost');await finish(endOp(active.value))}}
    finally{polling=false}
  }
  function applyGate(){applyAudioGate(stream,remote.value,active.value,muted.value,holdBlocked.value)}
  function toggleMute(){if(!stream)return;muted.value=!muted.value;applyGate()}
  async function setHold(desired){
    const row=active.value,g=generation
    if(!row||row.status!=='Connected'||holdBusy.value)return
    // Stop sending and playing audio immediately; never resume on an uncertain RPC.
    holdBusy.value=true;holdBlocked.value=true;holdIntent.value=desired;holdError.value='';applyGate()
    try{
      const next=await rpc('set_hold',{name:row.name,token:device,held:desired?1:0,revision:row.hold_revision||0})
      if(g!==generation)return
      if(!activeStatus.has(next.status)){cleanup();return}
      active.value=mergeHold(active.value,next)
      if(!!active.value.self_held!==desired){
        holdError.value='Call hold changed. Please retry or resume.'
        return
      }
      holdBlocked.value=false;holdIntent.value=null;applyGate()
    }catch{if(g===generation)holdError.value='Hold update was not confirmed. Audio remains paused; retry the request or explicitly resume.'}
    finally{if(g===generation)holdBusy.value=false}
  }
  return {enabled,reason,checking,active,incoming,busy,muted,remote,error,microphones,microphone,speakers,quality,switching,mediaError,elapsed,refreshDevices,selectMicrophone,status,refresh,revoke,start,accept,reject,tick,toggleMute,toggleHold:()=>setHold(!selfHeld.value),retryHold:()=>holdIntent.value!==null&&setHold(holdIntent.value),holdBusy,holdError,holdIntent,held,selfHeld,cleanup,end:()=>active.value&&finish(endOp(active.value))}
}
export function useInternalCall(){return instance||(instance=create())}
