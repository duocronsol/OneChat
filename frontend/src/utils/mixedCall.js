// Dependency-injected coordinator, keeping provider and device claims inside
// the two existing composables. Never resume a target before confirmed hold.
export function createMixedCall({ref,inbound,outbound}){
 const switching=ref(false),error=ref('')
 function canHoldAnswer(row){
  const out=outbound.active.value
  return !!(row?.can_hold_outbound_answer===true&&out&&row.account===out.account&&row.contact!==out.contact
    &&['Connected','Held'].includes(out.status)&&outbound.connection.value==='connected'
    &&!inbound.active.value&&!inbound.background.value&&!inbound.busy.value
    &&!outbound.busy.value&&!outbound.commanding.value&&!switching.value)
 }
 async function holdAndAnswer(row){
  if(!canHoldAnswer(row))return false
  const source=outbound.active.value.name
  switching.value=true;error.value=''
  try{
   if(!await outbound.control('hold')||outbound.active.value?.name!==source)throw Error('Outgoing call hold could not be confirmed.')
   const held=outbound.heldSource()
   if(!held||held.name!==source)throw Error('Outgoing call is no longer available.')
   return !!await inbound.answerAfterOutbound(row,held)
  }catch(e){error.value=e?.message||'Second call could not be connected.';throw e}
  finally{switching.value=false}
 }
 function canHoldDial(contact,permission){
  const row=inbound.active.value
  return !!(contact&&permission?.mixed_ready===true&&permission?.outbound_ready===true&&permission?.can_call===true
    &&row&&row.contact!==contact&&row.account===permission.account&&['Connected','Held'].includes(row.status)
    &&inbound.state?.value==='connected'&&!inbound.background.value&&!inbound.busy.value&&!inbound.holdBlocked?.value
    &&!outbound.active.value&&!outbound.busy.value&&!outbound.commanding.value&&!switching.value)
 }
 async function holdAndDial(contact,permission,issue=null){
  if(!canHoldDial(contact,permission))return false
  const source=inbound.active.value.name
  switching.value=true;error.value=''
  try{
   if(!await inbound.control('hold')||inbound.active.value?.name!==source)
     throw Error('Incoming call hold could not be confirmed.')
   const held=inbound.heldSource()
   if(!held||held.name!==source||held.account!==permission.account||held.contact===contact)
     throw Error('Incoming call is no longer available.')
   if(!await (issue?outbound.start(contact,held,issue):outbound.start(contact,held)))
     throw Error('Outgoing call could not be started. Resume the held call explicitly.')
   return true
  }catch(e){error.value=e?.message||'Outgoing call could not be connected.';throw e}
  finally{switching.value=false}
 }
 function canSwap(){
  const a=inbound.active.value,b=outbound.active.value
  return !!(a&&b&&!inbound.background.value&&!switching.value&&!inbound.busy.value&&!outbound.busy.value&&!outbound.commanding.value
    &&((a.status==='Connected'&&b.status==='Held')||(a.status==='Held'&&b.status==='Connected')))
 }
 async function swap(){
  if(!canSwap())return false
  const source=inbound.active.value.status==='Connected'?inbound:outbound
  const target=source===inbound?outbound:inbound
  const a=source.active.value.name,b=target.active.value.name
  switching.value=true;error.value=''
  try{
   if(!await source.control('hold')||source.active.value?.name!==a||source.active.value.status!=='Held'
     ||target.active.value?.name!==b||target.active.value.status!=='Held')throw Error('Call hold could not be confirmed.')
   if(!await target.control('resume')||target.active.value?.name!==b||target.active.value.status!=='Connected')
     throw Error('Switch could not be confirmed. Resume a held call explicitly.')
   return true
  }catch(e){error.value=e?.message||'Call switch could not be confirmed.';return false}
  finally{switching.value=false}
 }
 return {switching,error,canHoldAnswer,holdAndAnswer,canHoldDial,holdAndDial,canSwap,swap}
}
