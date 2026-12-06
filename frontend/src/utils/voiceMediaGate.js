export function voiceAudioPaused(row,blocked=false){
 return blocked||row?.status!=='Connected'
}
export function applyVoiceAudioGate(local,remote,row,muted,blocked=false){
 const paused=voiceAudioPaused(row,blocked)
 for(const t of local?.getAudioTracks()||[])t.enabled=!(paused||muted)
 for(const t of remote?.getAudioTracks()||[])t.enabled=!paused
}
export function holdOperationConfirmed(row,op){
 return op==='hold'?row?.status==='Held':op==='resume'?row?.status==='Connected':false
}
