import {gatherVoiceIce} from '../composables/voiceIce.js'
import {relayCandidate} from './internalCallReadiness.js'

// Candidate allocation only. No microphone, no audio, no call session.
export async function testRelay(fetchConfig, signal, scope=globalThis, gather=gatherVoiceIce){
  let pc,channel
  if(!scope.isSecureContext||!scope.RTCPeerConnection)return 'unsupported'
  if(signal.aborted)return 'cancelled'
  try{
    const result=await fetchConfig()
    if(signal.aborted)return 'cancelled'
    if(result.state!=='configured'||!Array.isArray(result.ice_servers)||!result.ice_servers.some(row=>row.credential))return result.state==='paused'?'paused':'relay_missing'
    pc=new scope.RTCPeerConnection({iceServers:result.ice_servers,iceTransportPolicy:'relay'})
    channel=pc.createDataChannel('onechat-relay-test')
    await pc.setLocalDescription(await pc.createOffer())
    await gather(pc,signal,{relayConfigured:true,budgetMs:8000})
    if(signal.aborted)return 'cancelled'
    return relayCandidate(pc.localDescription?.sdp)?'allocated':'no_relay'
  }catch{
    return signal.aborted?'cancelled':'failed'
  }finally{
    try{channel?.close()}catch{}
    try{pc?.close()}catch{}
  }
}
