// Advisory directory snapshot. The server still checks current capacity and DND.
export function callPresence(row){return row?.call_presence||'Unknown'}
export function canCallAgent(row){return !!row?.extension&&!row.self&&callPresence(row)==='Available'}
export function presenceMessage(row){
  return ({'Busy':'Agent is already on a call.','Do not disturb':'Agent is not accepting internal calls.','Away':'Agent is away.','Unknown':'Refresh the directory to check availability.'})[callPresence(row)]||''
}
