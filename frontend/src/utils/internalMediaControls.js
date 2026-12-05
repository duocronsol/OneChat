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
