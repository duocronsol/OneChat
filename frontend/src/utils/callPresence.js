// Advisory directory snapshot. The server still checks current capacity and DND.
export function callPresence(row){return row?.call_presence||'Unknown'}
export function canCallAgent(row){return !!row?.extension&&!row.self&&callPresence(row)==='Available'}
export function presenceMessage(row){
  return ({'Busy':'Agent is already on a call.','Do not disturb':'Agent is not accepting internal calls.','Away':'Agent is away.','Unknown':'Refresh the directory to check availability.'})[callPresence(row)]||''
}

export function participantLabel(row,active){
  if(!row||!active||!['Ringing','Connecting','Connected'].includes(active.status))return ''
  const peer=active.role==='caller'?active.callee:active.role==='callee'?active.caller:null
  const self=active.role==='caller'?active.caller:active.role==='callee'?active.callee:null
  if(row.self&&row.user===self)return active.peer_name?'On call with '+active.peer_name:'On your call'
  if(!row.self&&row.user===peer)return 'On call with you'
  return ''
}
