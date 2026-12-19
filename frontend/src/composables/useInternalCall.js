// One authenticated browser-owned pilot call across routes. No persisted SDP.
import {computed,ref,shallowRef,isRef} from 'vue'
import {call} from 'frappe-ui'
import {gatherVoiceIce} from './voiceIce'
import {useVoiceCall} from './useVoiceCall'
import {useOutboundCall} from './useOutboundCall'
import {useConferenceCall} from './useConferenceCall'
import {callMediaOwner} from '@/utils/callMediaOwner'
import {nonce} from '@/utils/internalConversation'
import {audioConstraints,audioDevices,replaceMicrophone,inboundAudioStats,audioQualitySample} from '@/utils/internalMediaControls'
import {relayCandidate,readinessLabel,browserVoiceSupport} from '@/utils/internalCallReadiness'
import {holdPaused,applyAudioGate,mergeHold,transferFenced,transferredCall} from '@/utils/internalHold'
import {retryCallRequest,callError} from '@/utils/internalCallRetry'
import {sameSnapshot,accessFailure} from '@/utils/stableRefresh'
const API='onechat.calling.internal_signal.'
const activeStatus=new Set(['Ringing','Connecting','Connected'])
function token(){return nonce()+nonce()}
let primary,secondary,facade
function create(isSecondary=false){
  const sibling=()=>isSecondary?primary:secondary
  const enabled=ref(false),reason=ref('unavailable'),checking=ref(false),active=ref(null),incoming=ref(null),busy=ref(false),muted=ref(false),remote=shallowRef(null),error=ref('')
  const internalTransferReady=ref(false),conferenceConversionReady=ref(false)
  const secondReady=ref(false),pairReady=ref(false),pairBusy=ref(false),attendedOffer=ref(null),attendedReady=ref(false),outboundAttendedReady=ref(false)
  const microphones=ref([]),microphone=ref(''),switching=ref(false),mediaError=ref(''),elapsed=ref(0)
  const speakers=ref([]),quality=ref(null)
  const holdBusy=ref(false),holdBlocked=ref(false),holdError=ref(''),holdIntent=ref(null)
  const transferring=computed(()=>transferFenced(active.value)||['Commit','Adopt','Closing'].includes(active.value?.conference_conversion?.status))
  const held=computed(()=>holdPaused(active.value,holdBlocked.value||active.value?.anchor_confirmed===false||transferring.value))
  const selfHeld=computed(()=>!!(active.value?.self_held||holdBlocked.value))
  let connectedSince=0,deviceEpoch=0,lastSample=0,previousStats=null,statsPending=false
  let mediaClaim=null
  let device,peer,stream,controller,generation=0,polling=false,refreshing=false,lastOk=0,offerSent=false,answerSent=false,disconnectedAt=0
  const external=useVoiceCall(),outbound=useOutboundCall()
  const rpc=(method,args={})=>{const g=generation;return retryCallRequest((m,a)=>call(API+m,a),method,args,{current:()=>g===generation})}
  function cleanup(){
    ++generation;controller?.abort();controller=null
    if(peer){peer.ontrack=null;peer.close()}peer=null
    stream?.getTracks().forEach(t=>t.stop());stream=null;callMediaOwner.release(mediaClaim);mediaClaim=null;remote.value=null
    active.value=null;incoming.value=null;attendedOffer.value=null;device=null;busy.value=false;muted.value=false;offerSent=false;answerSent=false;lastOk=0;disconnectedAt=0
    microphones.value=[];microphone.value='';switching.value=false;mediaError.value='';elapsed.value=0;connectedSince=0;speakers.value=[];quality.value=null;previousStats=null;lastSample=0;statsPending=false;deviceEpoch++;holdBusy.value=false;holdBlocked.value=false;holdError.value='';holdIntent.value=null
  }
  let statusEpoch=0,lastIncomingOk=0
  async function status(silent=false){
    const g=generation,request=++statusEpoch;if(!silent)checking.value=true
    try{const r=await rpc('status');if(g===generation&&request===statusEpoch){enabled.value=!!r.enabled;pairReady.value=r.internal_pair_ready===true;secondReady.value=r.internal_second_ready===true;attendedReady.value=r.attended_ready===true;outboundAttendedReady.value=r.outbound_attended_ready===true;internalTransferReady.value=r.internal_transfer_ready===true;conferenceConversionReady.value=r.conference_conversion_ready===true;reason.value=r.reason||(r.enabled?'ready':'unavailable');return true}return false}
    catch(e){if(g===generation&&request===statusEpoch&&(!silent||accessFailure(e))){enabled.value=false;pairReady.value=false;secondReady.value=false;internalTransferReady.value=false;conferenceConversionReady.value=false;reason.value='unavailable';return true}return false}
    finally{if(request===statusEpoch)checking.value=false}
  }
  async function revoke(){cleanup();enabled.value=false;await status();if(enabled.value)await refresh()}
  function incomingAllowed(){
    const other=sibling()
    return !other?.busy.value&&(!isSecondary||!!other?.active.value)
  }
  async function refresh(){
    if(!enabled.value||active.value||busy.value||refreshing)return
    if(!incomingAllowed()){incoming.value=null;return}
    const g=generation;refreshing=true
    try{const r=await rpc('incoming');if(g===generation&&enabled.value&&!active.value&&!busy.value&&incomingAllowed()){const other=sibling()?.active.value;const next=(r.rows||[]).find(row=>!other||(secondReady.value&&row.waiting_kind==='internal'&&other.status==='Connected'))||null;lastIncomingOk=Date.now();if(!sameSnapshot(incoming.value,next))incoming.value=next}}catch(e){if(g===generation&&(accessFailure(e)||Date.now()-lastIncomingOk>10000))incoming.value=null}finally{refreshing=false}
  }
  async function initPeer(g){
    controller=new AbortController()
    const signal=controller.signal
    if(!browserVoiceSupport())throw new Error('Secure microphone access is required.')
    const audio=await navigator.mediaDevices.getUserMedia(audioConstraints(''))
    if(g!==generation||signal.aborted){audio.getTracks().forEach(t=>t.stop());throw new Error('Call cancelled')}
    stream=audio;applyGate()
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
    if(!stream||!peer||switching.value||transferring.value||active.value?.status!=='Connected'||!microphones.value.some(d=>d.id===id))return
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
    await pc.setLocalDescription(await (kind==='offer'||active.value?.anchored?pc.createOffer():pc.createAnswer()))
    await gatherVoiceIce(pc,controller.signal,{relayConfigured:true})
    if(g!==generation)throw new Error('Call cancelled')
    if(!relayCandidate(pc.localDescription?.sdp))throw new Error('No relay candidate available.')
    if(active.value?.anchored){
      const result=await rpc('anchor_offer',{name:active.value.name,token:device,sdp:pc.localDescription.sdp})
      if(g!==generation)return
      if(!result?.sdp)throw new Error('Internal media answer unavailable.')
      await pc.setRemoteDescription({type:'answer',sdp:result.sdp})
    }else await rpc('put_description',{name:active.value.name,token:device,kind,sdp:pc.localDescription.sdp})
    if(g!==generation)return
    if(kind==='offer')offerSent=true;else answerSent=true
  }
  async function finish(op){
    const row=active.value,claim=device
    cleanup()
    if(row&&claim)try{await rpc('action',{name:row.name,token:claim,op})}catch{}
  }
  function endOp(row){return row.status==='Ringing'?(row.role==='caller'?'cancel':'reject'):'hangup'}
  async function start(extension,source=null){
    if(!enabled.value){error.value=readinessLabel(reason.value);return}
    if(active.value||busy.value||(!source&&(external.active.value||external.busy.value||outbound.active.value||outbound.busy.value)))return false
    if(sibling()?.active.value&&source?.kind!=='internal')return false
    if(source&&(!pairReady.value||!source.owner||!source.name||!source.token||!['inbound','outbound','internal'].includes(source.kind)||(source.kind==='internal'&&!secondReady.value)))return false
    mediaClaim=source?(source.kind==='internal'?callMediaOwner.joinInternal(source.owner):callMediaOwner.join(source.owner,'internal')):callMediaOwner.claim('internal');if(!mediaClaim){error.value='Finish your current call first.';return}
    const g=++generation;busy.value=true;error.value='';device=source?source.token:token()
    const claim=device
    try{
      const row=await rpc('start',{extension,nonce:nonce(),token:claim,...(source?{held_kind:source.kind,held_name:source.name}:{})})
      if(g!==generation){if(activeStatus.has(row.status))rpc('action',{name:row.name,token:claim,op:endOp(row)}).catch(()=>{});return}
      if(!activeStatus.has(row.status))throw new Error('Call is no longer available.')
      active.value=row;incoming.value=null;lastOk=Date.now()
      await initPeer(g);await describe('offer',g);return true
    }catch(e){if(g===generation){error.value=callError(e,'Cannot start call. Please try again.');if(active.value)await finish(endOp(active.value));else cleanup()}}
    finally{if(g===generation)busy.value=false}
  }
  async function accept(source=null){
    if(!incoming.value||busy.value||active.value||(!source&&(external.active.value||external.busy.value||outbound.active.value||outbound.busy.value)))return false
    if(sibling()?.active.value&&source?.kind!=='internal')return false
    if(source?.kind==='internal'&&!secondReady.value)return false
    mediaClaim=source?(source.kind==='internal'?callMediaOwner.joinInternal(source.owner):callMediaOwner.join(source.owner,"internal")):callMediaOwner.claim("internal");if(!mediaClaim){error.value='Finish your current call first.';return}
    const row=incoming.value,g=++generation;busy.value=true;device=source?source.token:token();const claim=device;error.value=''
    try{
      const result=await rpc('action',{name:row.name,token:claim,op:'accept',...(source?{held_kind:source.kind,held_name:source.name}:{})})
      if(g!==generation){if(activeStatus.has(result.status))rpc('action',{name:result.name,token:claim,op:endOp(result)}).catch(()=>{});return}
      incoming.value=null
      if(result.status!=='Connecting')throw new Error('Call is no longer available.')
      active.value=result;lastOk=Date.now();await initPeer(g);if(result.anchored)await describe("offer",g);return true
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
      if(r.conference_adopt){
        if(r.conference_from!==active.value.name||!r.conference_adopt.participants?.some(p=>p.self)||!useConferenceCall().adopt(r.conference_adopt,{peer,stream,controller,device,owner:mediaClaim,remote:remote.value,muted:muted.value})){
          error.value='Conference handoff not confirmed.';cleanup();return
        }
        // The conference composable owns the original media objects now.
        peer=null;stream=null;controller=null;mediaClaim=null
        cleanup();return
      }
      if(!activeStatus.has(r.status)){cleanup();return}
      const {description,...row}=r
      if(row.name!==active.value.name){
        if(!transferredCall(active.value,row)){error.value='Call identity changed without confirmed media.';cleanup();return}
        holdBlocked.value=false;holdIntent.value=null;holdError.value='';attendedOffer.value=null
        active.value=row;connectedSince=Date.now();elapsed.value=0;applyGate()
      }else{
        if(row.anchored&&row.anchor_confirmed===undefined)row.anchor_confirmed=active.value?.anchor_confirmed
        const next=mergeHold(active.value,row);if(!sameSnapshot(active.value,next))active.value=next;applyGate()
      }
      if(row.status==='Connected'&&!connectedSince)connectedSince=Date.now()
      if(!row.internal_transfer&&!row.conference_conversion&&(attendedReady.value||outboundAttendedReady.value)&&row.anchored&&row.status==='Connected'&&!sibling()?.active.value&&!external.active.value&&!outbound.active.value){
        const args={consultation:row.name,device_token:device}
        const inboundOffer=attendedReady.value?await call('onechat.calling.attended.incoming',args).catch(()=>null):null
        const offer=inboundOffer||(outboundAttendedReady.value?await call('onechat.calling.outbound_attended.incoming',args).catch(()=>null):null)
        if(g===generation)attendedOffer.value=offer
      }else attendedOffer.value=null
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
  function applyGate(){applyAudioGate(stream,remote.value,active.value,muted.value,holdBlocked.value||(active.value?.anchored&&(active.value.status!=='Connected'||active.value.anchor_confirmed===false||transferring.value)))}
  function toggleMute(){if(!stream)return;muted.value=!muted.value;applyGate()}
  async function setHold(desired){
    const row=active.value,g=generation
    if(!row||row.status!=='Connected'||holdBusy.value||transferring.value)return
    // Stop sending and playing audio immediately; never resume on an uncertain RPC.
    holdBusy.value=true;holdBlocked.value=true;holdIntent.value=desired;holdError.value='';applyGate()
    try{
      const next=await rpc('set_hold',{name:row.name,token:device,held:desired?1:0,revision:row.hold_revision||0})
      if(g!==generation)return
      if(!activeStatus.has(next.status)){cleanup();return}
      active.value=mergeHold(active.value,next)
      if(!!active.value.self_held!==desired||(active.value.anchored&&active.value.anchor_confirmed!==true)){
        holdError.value='Call hold changed. Please retry or resume.'
        return
      }
      holdBlocked.value=false;holdIntent.value=null;applyGate();return true
    }catch{if(g===generation)holdError.value='Hold update was not confirmed. Audio remains paused; retry the request or explicitly resume.'}
    finally{if(g===generation)holdBusy.value=false}
  }
  function canConvertConference(){
    const row=active.value
    return !!(conferenceConversionReady.value&&canPair()&&!row.peer_held&&!row.internal_transfer&&!row.conference_conversion&&!attendedOffer.value&&!sibling()?.active.value)
  }
  async function startConferenceConversion(participants){
    if(!canConvertConference()||!Array.isArray(participants)||participants.length<1||participants.length>2)return false
    const g=generation,parent=active.value.name
    pairBusy.value=true;error.value=''
    try{
      if(!active.value.self_held&&!await setHold(true))throw Error('Call hold not confirmed.')
      if(g!==generation||active.value?.name!==parent)return false
      const result=await call('onechat.calling.conference_conversion.start',{parent,participants,token:device})
      if(g!==generation)return false
      if(!result?.name)throw Error('Conference request unavailable.')
      active.value={...active.value,conference_conversion:{name:result.name,role:'host',status:result.status}}
      return true
    }catch(e){if(g===generation)error.value=callError(e,'Conference request failed. You may resume your original call.');return false}
    finally{if(g===generation)pairBusy.value=false}
  }
  async function respondConferenceConversion(accept){
    const row=active.value,op=row?.conference_conversion,g=generation
    if(!op||op.status!=='Offered'||pairBusy.value||accept&&op.role!=='peer')return false
    pairBusy.value=true;error.value=''
    try{
      const result=await call('onechat.calling.conference_conversion.'+(accept?'accept':'cancel'),{name:op.name,parent:row.name,token:device})
      if(g===generation&&active.value?.name===row.name)active.value={...active.value,conference_conversion:result.status==='Cancelled'?null:{...op,status:result.status}}
      return result.status!=='Cancelled'||!accept
    }catch(e){if(g===generation)error.value=callError(e,'Conference response not confirmed.');return false}
    finally{if(g===generation)pairBusy.value=false}
  }
  function transferDevice(){return device}
  function canStartInternalTransfer(){
    const original=sibling()?.active.value,row=active.value
    return !!(internalTransferReady.value&&row?.anchored&&row.status==='Connected'&&!row.self_held&&!row.peer_held&&
      original?.anchored&&original.status==='Connected'&&original.self_held&&!original.peer_held&&
      !row.internal_transfer&&!original.internal_transfer&&!row.conference_conversion&&!original.conference_conversion&&!busy.value&&!holdBusy.value&&!pairBusy.value&&!holdBlocked.value&&
      !sibling()?.busy.value&&!sibling()?.holdBusy.value&&!sibling()?.holdBlocked.value&&
      !external.active.value&&!outbound.active.value&&device&&device===sibling()?.transferDevice())
  }
  async function startInternalTransfer(){
    if(!canStartInternalTransfer())return false
    const g=generation,original=sibling().active.value.name,consultation=active.value.name
    pairBusy.value=true;error.value=''
    try{
      const result=await call('onechat.calling.internal_transfer.start',{original,consultation,token:device})
      if(g!==generation)return false
      if(!result?.name)throw Error('Transfer unavailable.')
      active.value={...active.value,internal_transfer:{name:result.name,status:result.status,role:'source'}}
      return true
    }catch(e){if(g===generation)error.value=callError(e,'Transfer unavailable.');return false}
    finally{if(g===generation)pairBusy.value=false}
  }
  async function acceptInternalTransfer(){
    const row=active.value,op=row?.internal_transfer,g=generation
    if(!op||op.status!=='Offered'||op.role==='source'||op.accepted||pairBusy.value||busy.value)return false
    pairBusy.value=true;error.value=''
    try{
      if(op.role==='target'&&!row.self_held&&!await setHold(true))throw Error('Consultation hold not confirmed.')
      if(g!==generation||active.value?.name!==row.name)return false
      const result=await call('onechat.calling.internal_transfer.accept',{name:op.name,leg:row.name,token:device})
      if(g===generation&&active.value?.name===row.name){
        if(result.status==='Cancelled'){error.value='Transfer cancelled or expired.';return false}
        active.value={...active.value,internal_transfer:{...op,status:result.status,accepted:true}}
      }
      return true
    }catch(e){if(g===generation)error.value=callError(e,'Transfer acceptance not confirmed.');return false}
    finally{if(g===generation)pairBusy.value=false}
  }
  async function cancelInternalTransfer(){
    const row=active.value,op=row?.internal_transfer,g=generation
    if(!op||op.status!=='Offered'||pairBusy.value)return
    pairBusy.value=true
    try{
      const result=await call('onechat.calling.internal_transfer.cancel',{name:op.name,leg:row.name,token:device})
      if(g===generation&&active.value?.name===row.name)active.value={...active.value,internal_transfer:result.status==='Cancelled'?null:{...op,status:result.status}}
    }catch(e){if(g===generation)error.value=callError(e,'Transfer cancellation not confirmed.')}
    finally{if(g===generation)pairBusy.value=false}
  }
  async function acceptAttended(){
    const offer=attendedOffer.value
    if(!offer||pairBusy.value||!active.value?.anchored||sibling()?.active.value||external.active.value||outbound.active.value)return false
    pairBusy.value=true
    try{
      if(!active.value.self_held&&!await setHold(true))throw Error('Consultation hold not confirmed.')
      const source=heldSource()
      if(!source)throw Error('Consultation device no longer available.')
      const ok=offer.kind==='outbound'?await outbound.acceptAttended(offer,source):await external.answerAfterInternal({name:offer.name,can_hold_internal_answer:true,attended_offer:true},source)
      if(ok)attendedOffer.value=null
      return !!ok
    }catch(e){error.value=e?.message||'Transfer not confirmed.';return false}
    finally{pairBusy.value=false}
  }
  async function declineAttended(){
    if(!attendedOffer.value||!device)return
    await call(attendedOffer.value.kind==='outbound'?'onechat.calling.outbound_attended.cancel':'onechat.calling.attended.cancel',{name:attendedOffer.value.name,device_token:device})
    attendedOffer.value=null
  }
  function canStartAfterExternal(){
    return !!(pairReady.value&&!sibling()?.active.value&&!active.value&&!busy.value&&!pairBusy.value&&!external.background.value&&
      ((external.active.value&&['Connected','Held'].includes(external.active.value.status)&&external.state.value==='connected'&&!external.busy.value&&!outbound.active.value&&!outbound.busy.value)||
       (outbound.active.value&&['Connected','Held'].includes(outbound.active.value.status)&&outbound.connection.value==='connected'&&!outbound.busy.value&&!outbound.commanding.value&&!external.active.value&&!external.busy.value)))
  }
  function canAnswerWaiting(){
    return !!(incoming.value?.waiting&&(incoming.value.waiting_kind==='internal'?secondReady.value&&sibling()?.canPair():canStartAfterExternal()))
  }
  async function holdAndAccept(){
    if(!canAnswerWaiting())return false
    if(incoming.value.waiting_kind==='internal'){
      const row=incoming.value.name
      try{return await sibling().holdForPair(source=>incoming.value?.name===row?accept(source):false)}
      catch(e){error.value=e?.message||'Unable to answer waiting call.';return false}
    }
    const row=incoming.value.name,source=external.active.value?external:outbound,kind=source===external?'inbound':'outbound',name=source.active.value.name
    pairBusy.value=true
    try{
      if(source.active.value.status!=='Held'&&!await source.control('hold'))throw Error('Original hold not confirmed.')
      const held=source.heldSource()
      if(!held||held.name!==name||incoming.value?.name!==row)throw Error('Waiting offer is no longer available. Resume your held call explicitly.')
      return await accept({...held,kind})
    }catch(e){error.value=e?.message||'Unable to answer waiting call.';return false}
    finally{pairBusy.value=false}
  }
  async function startAfterExternal(extension){
    if(!canStartAfterExternal())return false
    const source=external.active.value?external:outbound,kind=source===external?'inbound':'outbound',name=source.active.value.name
    pairBusy.value=true
    try{
      if(!await source.control('hold')||source.active.value?.name!==name||source.active.value.status!=='Held')throw Error('Original call hold not confirmed.')
      const held=source.heldSource()
      if(!held||held.name!==name)throw Error('Original call is no longer available.')
      return await start(extension,{...held,kind})
    }catch(e){error.value=e?.message||'Unable to start the internal call. Resume the held call explicitly.';return false}
    finally{pairBusy.value=false}
  }
  function canPair(){
    return !!(pairReady.value&&!active.value?.internal_transfer&&!active.value?.conference_conversion&&active.value?.anchored&&active.value.status==='Connected'&&peer?.connectionState==='connected'&&active.value.anchor_confirmed!==false&&!holdBlocked.value&&!busy.value&&!holdBusy.value&&!pairBusy.value&&!external.active.value&&!external.background.value&&!external.busy.value&&!outbound.active.value&&!outbound.busy.value&&callMediaOwner.owns(mediaClaim)&&callMediaOwner.count()===1)
  }
  function heldSource(){
    if(!active.value?.self_held||holdBlocked.value||!device||!callMediaOwner.owns(mediaClaim)||callMediaOwner.count()!==1)return null
    return {kind:'internal',name:active.value.name,token:device,owner:mediaClaim}
  }
  async function holdForPair(connect){
    if(!canPair())return false
    const name=active.value.name
    pairBusy.value=true
    try{
      if(!await setHold(true)||active.value?.name!==name)throw Error('Internal hold not confirmed.')
      const source=heldSource()
      if(!source)throw Error('Internal call is no longer available.')
      return await connect(source)
    }finally{pairBusy.value=false}
  }
  function canHoldAnswer(row){return !!(row?.can_hold_internal_answer&&canPair())}
  function holdAndAnswer(row){return canHoldAnswer(row)?holdForPair(source=>external.answerAfterInternal(row,source)):false}
  function canHoldDial(permission){return !!(permission?.internal_pair_ready&&permission.can_call&&permission.outbound_ready&&canPair())}
  function holdAndDial(contact,permission,issue=null){return canHoldDial(permission)?holdForPair(source=>issue?outbound.start(contact,source,issue):outbound.start(contact,source)):false}
  function pairedExternal(){
    if(external.active.value&&!external.background.value&&!outbound.active.value)return external
    if(outbound.active.value&&!external.active.value)return outbound
    return null
  }
  function canSwapPair(){
    const other=sibling()
    if(active.value?.internal_transfer||other?.active.value?.internal_transfer||active.value?.conference_conversion||other?.active.value?.conference_conversion)return false
    if(other?.active.value){
      return !!(active.value?.anchored&&other.active.value.anchored&&active.value.status==='Connected'&&other.active.value.status==='Connected'&&!busy.value&&!other.busy.value&&!holdBusy.value&&!other.holdBusy.value&&!pairBusy.value&&!other.pairBusy.value&&!holdBlocked.value&&!other.holdBlocked.value&&!external.active.value&&!outbound.active.value&&!!active.value.self_held!==!!other.active.value.self_held)
    }
    const source=pairedExternal()
    return !!(active.value?.anchored&&active.value.status==='Connected'&&source&&['Connected','Held'].includes(source.active.value.status)&&!busy.value&&!holdBusy.value&&!pairBusy.value&&!source.busy.value&&!source.commanding?.value&&!holdBlocked.value&&
      ((active.value.self_held&&source.active.value.status==='Connected')||(!active.value.self_held&&source.active.value.status==='Held')))
  }
  async function swapPair(){
    if(!canSwapPair())return false
    const name=active.value.name,internal=sibling()
    if(internal?.active.value){
      const otherName=internal.active.value.name
      pairBusy.value=true;internal.pairBusy.value=true
      try{
        if(active.value.self_held){
          if(!await internal.setHold(true)||internal.active.value?.name!==otherName||active.value?.name!==name)return false
          return !!await setHold(false)
        }
        if(!await setHold(true)||active.value?.name!==name||internal.active.value?.name!==otherName)return false
        return !!await internal.setHold(false)
      }catch(e){error.value=e?.message||'Switch not confirmed. Resume explicitly.';return false}
      finally{pairBusy.value=false;internal.pairBusy.value=false}
    }
    const other=pairedExternal()
    pairBusy.value=true
    try{
      if(active.value.self_held){
        if(!await other.control('hold')||other.active.value?.status!=='Held'||active.value?.name!==name)return false
        return !!await setHold(false)
      }
      if(!await setHold(true)||active.value?.name!==name)return false
      return !!await other.control('resume')
    }catch(e){error.value=e?.message||'Switch not confirmed. Resume explicitly.';return false}
    finally{pairBusy.value=false}
  }
  return {enabled,reason,checking,transferring,conferenceConversionReady,canConvertConference,startConferenceConversion,respondConferenceConversion,internalTransferReady,transferDevice,canStartInternalTransfer,startInternalTransfer,acceptInternalTransfer,cancelInternalTransfer,secondReady,canPair,holdForPair,setHold,holdBlocked,pairReady,pairBusy,attendedOffer,attendedReady,acceptAttended,declineAttended,canAnswerWaiting,holdAndAccept,canStartAfterExternal,startAfterExternal,canHoldAnswer,holdAndAnswer,canHoldDial,holdAndDial,canSwapPair,swapPair,active,incoming,busy,muted,remote,error,microphones,microphone,speakers,quality,switching,mediaError,elapsed,refreshDevices,selectMicrophone,status,refresh,revoke,start,accept,reject,tick,toggleMute,toggleHold:()=>setHold(!selfHeld.value),retryHold:()=>holdIntent.value!==null&&setHold(holdIntent.value),holdBusy,holdError,holdIntent,held,selfHeld,cleanup,end:()=>active.value&&!transferring.value&&finish(endOp(active.value))}
}
export function useInternalCallSlot(isSecondary=false){
  if(isSecondary)return secondary||(secondary=create(true))
  return primary||(primary=create(false))
}
export function useInternalCall(){
  if(facade)return facade
  const a=useInternalCallSlot(),b=useInternalCallSlot(true)
  const chosen=()=>a.active.value||a.busy.value?a:b.active.value||b.busy.value?b:a
  const idle=()=>chosen()===a?b:a
  facade={}
  for(const key of Object.keys(a)){
    if(isRef(a[key]))facade[key]=computed(()=>chosen()[key].value)
    else facade[key]=(...args)=>chosen()[key](...args)
  }
  facade.busy=computed(()=>a.busy.value||b.busy.value)
  facade.pairBusy=computed(()=>a.pairBusy.value||b.pairBusy.value)
  facade.incoming=computed(()=>a.incoming.value||b.incoming.value)
  facade.status=(...args)=>Promise.all([a.status(...args),b.status(...args)]).then(rows=>rows.some(Boolean))
  facade.refresh=()=>Promise.all([a.refresh(),b.refresh()])
  facade.cleanup=()=>{a.cleanup();b.cleanup()}
  facade.revoke=()=>Promise.all([a.revoke(),b.revoke()])
  facade.canStartAfterInternal=()=>!!(chosen().secondReady.value&&idle().secondReady.value&&chosen().canPair()&&!idle().active.value&&!idle().busy.value)
  facade.startAfterInternal=async extension=>{
    if(!facade.canStartAfterInternal())return false
    const source=chosen(),target=idle()
    try{return await source.holdForPair(held=>target.start(extension,held))}
    catch(e){source.error.value=e?.message||'Cannot start another internal call.';return false}
  }
  return facade
}
