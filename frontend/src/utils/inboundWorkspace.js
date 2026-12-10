// One device claim for at most two inbound legs. Other transports still
// share the original global microphone fence. Server admission is authoritative.
export function createInboundWorkspace({ref,computed,createLeg,claimMedia,joinMedia,releaseMedia,makeToken,soleOwner=()=>true}){
  const foreground=ref(0),switching=ref(false)
  let globalClaim=null,token=null,operation=0,joinedOutbound=false
  const claims=[null,null],failures=[0,0]
  const shared={
    foreground:slot=>foreground.value===slot,
    claim(slot,heldName){
      if(claims[slot])return null
      if(!globalClaim){
        if(heldName && typeof heldName==='object'){
          token=heldName.token
          globalClaim=joinMedia?.(heldName.owner)
          joinedOutbound=!!globalClaim
        }else{
          if(heldName)return null
          token=makeToken()
          if(!token)return null
          globalClaim=claimMedia('whatsapp')
        }
        if(!globalClaim){token=null;return null}
      }else if(!heldName || typeof heldName==='object' || !claims[1-slot] || !soleOwner(globalClaim))return null
      return claims[slot]=Object.freeze({token})
    },
    release(slot,claim){
      if(!claim||claims[slot]!==claim)return
      claims[slot]=null;failures[slot]=0
      if(!claims.some(Boolean)){releaseMedia(globalClaim);globalClaim=null;token=null;joinedOutbound=false}
    }
  }
  const legs=[createLeg(shared,0),createLeg(shared,1)]
  const current=()=>legs[foreground.value],other=()=>legs[1-foreground.value]
  const select=index=>{
    foreground.value=index
    for(const leg of legs)leg.applyGate()
  }
  const promote=()=>{if(!current().active.value&&!current().busy.value&&other().active.value)select(1-foreground.value)}
  const active=computed(()=>current().active.value),background=computed(()=>other().active.value)
  const busy=computed(()=>switching.value||legs.some(leg=>leg.busy.value))
  const fields=['moving','state','muted','remote','pending','pendingDeadline','holdBlocked','holdError','holdIntent']
  const projected=Object.fromEntries(fields.map(key=>[key,computed(()=>current()[key]?.value)]))
  async function answer(row){
    if(active.value||background.value||busy.value)return false
    return current().answer(row)
  }
  async function answerAfterOutbound(row,source){
    if(active.value||background.value||busy.value||!row?.can_hold_outbound_answer||!source?.name||!source?.token)return false
    return current().answer(row,source)
  }
  async function answerAfterInternal(row,source){
    if(active.value||background.value||busy.value||!row?.can_hold_internal_answer||source?.kind!=='internal'||!source.name||!source.token)return false
    return current().answer(row,source)
  }
  function heldSource(){
    const leg=current(),row=leg.active.value
    if(!globalClaim||!token||!row||row.status!=='Held'||leg.state.value!=='connected'||leg.holdBlocked.value
       ||busy.value||background.value||!soleOwner(globalClaim))return null
    return {name:row.name,account:row.account,contact:row.contact,token,owner:globalClaim}
  }
  function canHoldAnswer(row){
    return !!(row?.can_hold_answer===true && !joinedOutbound && soleOwner(globalClaim) && active.value && !background.value&&!busy.value
      && row.account===active.value.account&&row.name!==active.value.name
      && ['Connected','Held'].includes(active.value.status)&&current().state.value==='connected')
  }
  async function holdAndAnswer(row){
    if(!canHoldAnswer(row))return false
    const original=foreground.value,old=current(),candidate=other(),epoch=++operation
    switching.value=true
    try{
      if(!await old.control('hold'))throw new Error('Original call hold could not be confirmed.')
      if(epoch!==operation)return false
      if(old.active.value?.status!=='Held')throw new Error('Original call is no longer on hold.')
      select(1-original)
      const ok=await candidate.answer(row,old.active.value.name)
      if(epoch!==operation)return false
      if(!ok&&!candidate.active.value)select(original)
      return !!ok
    }catch(e){
      if(epoch!==operation)return false
      if(!candidate.active.value)select(original)
      throw e
    }finally{if(epoch===operation){switching.value=false;promote()}}
  }
  async function swap(){
    if(!active.value||!background.value||busy.value||background.value.status!=='Held')return false
    const oldIndex=foreground.value,old=current(),target=other(),epoch=++operation
    switching.value=true
    try{
      if(!await old.control('hold')||old.active.value?.status!=='Held')return false
      if(epoch!==operation)return false
      select(1-oldIndex)
      const ok=await target.control('resume')
      if(epoch!==operation)return false
      if(!ok){select(oldIndex);return false}
      return true
    }catch(e){if(epoch!==operation)return false;select(oldIndex);throw e}
    finally{if(epoch===operation){switching.value=false;promote()}}
  }
  async function control(op){if(switching.value)return false;try{return await current().control(op)}finally{promote()}}
  async function endHeld(){if(switching.value||!background.value||busy.value)return false;return other().control('hangup')}
  async function transfer(destination,kind){if(switching.value)return false;try{return await current().transfer(destination,kind)}finally{promote()}}
  async function heartbeat(){
    const results=await Promise.allSettled(legs.map(async (leg,i)=>{
      if(!leg.active.value||leg.busy.value)return
      const name=leg.active.value.name
      try{await leg.heartbeat();failures[i]=0}
      catch(e){if(leg.active.value?.name===name&&++failures[i]>=3)leg.release();throw e}
    }))
    promote()
    if(results.some(r=>r.status==='rejected'))throw new Error('Call state could not be confirmed. Affected audio paused.')
  }
  function cancelPending(){if(!current().active.value){current().release();promote()}}
  function release(){++operation;switching.value=false;for(const leg of legs)leg.release();select(0)}
  return {active,background,busy,switching,...projected,answer,answerAfterOutbound,answerAfterInternal,beginAttended:(consultation)=>!background.value&&!switching.value?current().beginAttended(consultation):false,cancelAttended:()=>current().cancelAttended(),heldSource,canHoldAnswer,holdAndAnswer,swap,endHeld,
    control,transfer,heartbeat,cancelPending,release,moveHandset:()=>!switching.value&&!background.value&&soleOwner(globalClaim)?current().moveHandset():false,cancelMove:()=>current().cancelMove(),toggleMute:()=>current().toggleMute()}
}
