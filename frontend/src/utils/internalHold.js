// Both participants must resume; user mute remains independent of hold.
export function holdPaused(row,blocked=false) {
  return !!(blocked||row?.self_held||row?.peer_held)
}
export function applyAudioGate(local,remote,row,muted,blocked=false) {
  const held=holdPaused(row,blocked)
  for(const track of local?.getAudioTracks()||[])track.enabled=!(held||muted)
  for(const track of remote?.getAudioTracks()||[])track.enabled=!held
}
export function mergeHold(current,next) {
  if(!current||current.name!==next.name||next.status!=='Connected')return next
  if(Number(next.hold_revision||0)>=Number(current.hold_revision||0))return next
  return {...next,self_held:current.self_held,peer_held:current.peer_held,hold_revision:current.hold_revision}
}
