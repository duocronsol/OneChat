// Audio stays isolated during negotiation, hold and any uncertain request.
export function conferenceAudioGate(local,remote,row,blocked=false){
  const open=row?.status==='Connected'&&row?.room_status==='Open'&&!row.held&&!blocked
  for(const t of local?.getAudioTracks?.()||[])t.enabled=!!open&&!row.muted
  for(const t of remote?.getAudioTracks?.()||[])t.enabled=!!open
}
export function conferenceTargetOptions(members,participants=[]){
  const used=new Set(participants.map(p=>p.user))
  return (members||[]).filter(m=>!m.self&&m.user&&!used.has(m.user))
}

// Selection is always bounded and only includes directory-eligible users.
export function toggleConferenceSelection(selected,user,eligible){
  if(selected.includes(user))return selected.filter(x=>x!==user)
  if(!eligible||selected.length>=3)return selected
  return [...selected,user]
}
