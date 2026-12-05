// Local-only media controls. Never persist device IDs or report them to the server.
export function audioConstraints(deviceId) {
  return {audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true,
    ...(deviceId?{deviceId:{exact:deviceId}}:{})},video:false}
}
export function audioDevices(devices,kind) {
  return devices.filter(d=>d.kind===kind&&d.deviceId).map((d,i)=>({id:d.deviceId,label:d.label||`${kind==='audioinput'?'Microphone':'Speaker'} ${i+1}`}))
}
export async function replaceMicrophone({mediaDevices,peer,stream,deviceId,muted,isCurrent}) {
  const replacement=await mediaDevices.getUserMedia(audioConstraints(deviceId))
  const track=replacement.getAudioTracks()[0]
  let adopted=false
  try {
    if(!track||!isCurrent())throw new Error('Call cancelled')
    const sender=peer.getSenders().find(s=>s.track?.kind==='audio')
    if(!sender)throw new Error('Microphone is unavailable')
    track.enabled=false
    await sender.replaceTrack(track)
    if(!isCurrent())throw new Error('Call cancelled')
    track.enabled=!muted()
    for(const old of stream.getAudioTracks()){stream.removeTrack(old);old.stop()}
    stream.addTrack(track)
    adopted=true
  } finally {
    for(const t of replacement.getTracks())if(!adopted||t!==track)t.stop()
  }
}
export function elapsedLabel(seconds) {
  const n=Math.max(0,Math.floor(Number(seconds)||0))
  return [Math.floor(n/60),n%60].map(v=>String(v).padStart(2,'0')).join(':')
}
// Select only an audio output explicitly chosen in this call; unsupported
// browsers keep using the system output. No persisted hardware identifiers.
export async function selectAudioOutput(element,id) {
  if(typeof element?.setSinkId!=='function')return false
  await element.setSinkId(id)
  return true
}
export function inboundAudioStats(report) {
  // Only report aggregate audio measurements, not candidates, addresses,
  // SDP, identifiers or audio contents. Missing browser stats stay unknown.
  let packets=0,lost=0,jitter=null,found=false
  for(const row of report.values()){
    if(row.type!=='inbound-rtp'||(row.kind||row.mediaType)!=='audio'||row.isRemote)continue
    if(!Number.isFinite(row.packetsReceived)||!Number.isFinite(row.packetsLost))continue
    found=true;packets+=Math.max(0,row.packetsReceived);lost+=Math.max(0,row.packetsLost)
    if(Number.isFinite(row.jitter)&&row.jitter>=0)jitter=Math.max(jitter??0,row.jitter*1000)
  }
  return found?{packets,lost,jitter}:null
}
export function audioQualitySample(previous,current) {
  if(!current)return null
  let loss=null
  if(previous){
    const packets=current.packets-previous.packets,lost=current.lost-previous.lost
    if(packets>=0&&lost>=0&&packets+lost>0)loss=100*lost/(packets+lost)
  }
  return {jitter:current.jitter===null?null:Math.round(current.jitter),loss:loss===null?null:Math.round(loss*10)/10}
}
