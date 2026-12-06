// The permission-checked API is authoritative: never infer answer eligibility.
export function waitingCalls(rows){
  return (rows||[]).filter(row=>['Ringing','Queued'].includes(row.status)&&(row.can_answer||row.waiting_for_you||row.can_redirect))
    .sort((a,b)=>Number(!!b.can_answer)-Number(!!a.can_answer)|| (b.wait_seconds||0)-(a.wait_seconds||0))
}
export function waitingOnly(row,localBusy){
  return !!row&&(!row.can_answer||localBusy)
}
