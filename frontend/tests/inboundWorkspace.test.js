import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createInboundWorkspace } from '../src/utils/inboundWorkspace.js'
import { createMediaOwner } from '../src/utils/callMediaOwner.js'

function fixture(){
 const ref=value=>({value}),computed=get=>({get value(){return get()}})
 const owner=createMediaOwner(),effects=[],legs=[]
 const makeLeg=(shared,slot)=>{
   let claim
   const active=ref(null),busy=ref(false),state=ref('idle')
   const leg={active,busy,state,muted:ref(false),remote:ref(null),pending:ref(null),pendingDeadline:ref(0),holdBlocked:ref(false),holdError:ref(''),holdIntent:ref(null),
    applyGate(){effects.push(['gate',slot,shared.foreground(slot),active.value?.status])},
    async answer(row,heldName){
     claim=shared.claim(slot,heldName)
     if(!claim)return false
     effects.push(['answer',slot,row.name,heldName,claim.token])
     if(leg.rejectAnswer){leg.release();throw Error('denied')}
     active.value={...row,status:'Connected'}
     state.value='connected';return true
    },
    async control(op){
     effects.push([op,slot,active.value?.name])
     if(leg.rejectControl===op)return false
     if(op==='hangup')leg.release()
     else if(active.value)active.value={...active.value,status:op==='hold'?'Held':'Connected'}
     return true
    },
    async heartbeat(){if(leg.failHeartbeat)throw Error('lost')},
    async transfer(){leg.release();return true},
    toggleMute(){leg.muted.value=!leg.muted.value},
    release(){active.value=null;busy.value=false;state.value='idle';shared.release(slot,claim);claim=null}
   }
   legs.push(leg);return leg
 }
 const workspace=createInboundWorkspace({ref,computed,createLeg:makeLeg,claimMedia:kind=>owner.claim(kind),joinMedia:parent=>owner.join(parent),soleOwner:claim=>owner.owns(claim)&&owner.count()===1,releaseMedia:claim=>owner.release(claim),makeToken:()=> 'a'.repeat(64)})
 return {workspace,owner,legs,effects}
}
const a={name:'a',account:'account',can_answer:true},b={name:'b',account:'account',can_answer:false,can_hold_answer:true},c={...b,name:'c'}
test('hold before second answer, swap and explicit resume after hangup',async()=>{
 const {workspace:w,owner,effects}=fixture()
 assert.equal(await w.answer(a),true)
 assert.equal(w.canHoldAnswer(b),true)
 assert.equal(await w.holdAndAnswer(b),true)
 assert.equal(w.active.value.name,'b')
 assert.equal(w.background.value.status,'Held')
 assert.equal(w.canHoldAnswer(c),false)
 assert.equal(await w.answer(c),false)
 const answers=effects.filter(e=>e[0]==='answer')
 assert.equal(answers[1][3],'a')
 assert.equal(answers[0][4],answers[1][4])
 assert.ok(effects.findIndex(e=>e[0]==='hold')<effects.findIndex(e=>e[0]==='answer'&&e[2]==='b'))
 assert.equal(owner.claim('internal'),null)
 assert.equal(await w.swap(),true)
 assert.equal(w.active.value.name,'a')
 assert.equal(w.background.value.name,'b')
 assert.equal(w.background.value.status,'Held')
 assert.equal(await w.control('hangup'),true)
 assert.equal(w.active.value.name,'b')
 assert.equal(w.active.value.status,'Held')
 assert.equal(owner.current(),'whatsapp')
 await w.control('resume')
 assert.equal(w.active.value.status,'Connected')
 await w.control('hangup')
 assert.equal(owner.current(),null)
})
test('failed hold does not attempt second answer',async()=>{
 const {workspace:w,legs,effects}=fixture()
 await w.answer(a);legs[0].rejectControl='hold'
 await assert.rejects(w.holdAndAnswer(b))
 assert.equal(effects.filter(e=>e[0]==='answer').length,1)
 assert.equal(w.active.value.name,'a')
})
test('failed candidate preserves original held leg, not auto-resume',async()=>{
 const {workspace:w,legs,owner,effects}=fixture()
 await w.answer(a);legs[1].rejectAnswer=true
 await assert.rejects(w.holdAndAnswer(b))
 assert.equal(w.active.value.name,'a')
 assert.equal(w.active.value.status,'Held')
 assert.equal(w.background.value,null)
 assert.equal(owner.current(),'whatsapp')
 assert.equal(effects.some(e=>e[0]==='resume'),false)
})
test('cross-account offer and generic offers denied',async()=>{
 const {workspace:w}=fixture()
 await w.answer(a)
 assert.equal(w.canHoldAnswer({...b,account:'other'}),false)
 assert.equal(w.canHoldAnswer({...b,can_hold_answer:false}),false)
})
test('failed resume during swap leaves both held and original selected',async()=>{
 const {workspace:w,legs}=fixture()
 await w.answer(a);await w.holdAndAnswer(b)
 legs[0].rejectControl='resume'
 assert.equal(await w.swap(),false)
 assert.equal(w.active.value.name,'b')
 assert.equal(w.active.value.status,'Held')
 assert.equal(w.background.value.status,'Held')
})
test('heartbeat failure releases only lost leg, not other peer or owner',async()=>{
 const {workspace:w,legs,owner}=fixture()
 await w.answer(a);await w.holdAndAnswer(b)
 legs[0].failHeartbeat=true
 for(let i=0;i<3;i++)await assert.rejects(w.heartbeat())
 assert.equal(w.background.value,null)
 assert.equal(w.active.value.name,'b')
 assert.equal(owner.current(),'whatsapp')
 w.release()
 assert.equal(owner.current(),null)
})
test('release during asynchronous hold never starts new candidate',async()=>{
 const {workspace:w,legs,effects}=fixture()
 await w.answer(a)
 let finish
 legs[0].control=()=>new Promise(resolve=>{finish=resolve})
 const work=w.holdAndAnswer(b)
 w.release();finish(true)
 assert.equal(await work,false)
 assert.equal(effects.filter(e=>e[0]==='answer').length,1)
 assert.equal(w.active.value,null)
})

test('mixed inbound joins only a live outbound owner and retains its independent claim',async()=>{
 const {workspace:w,owner,effects}=fixture()
 const outgoing=owner.claim('whatsapp')
 const source={name:'outgoing',token:'b'.repeat(64),owner:outgoing}
 const offered={...b,can_hold_outbound_answer:true}
 assert.equal(await w.answerAfterOutbound(offered,{...source,owner:{...outgoing}}),false)
 assert.equal(await w.answerAfterOutbound(offered,source),true)
 assert.equal(effects.find(e=>e[0]==='answer')[4],source.token)
 assert.equal(owner.count(),2)
 assert.equal(w.canHoldAnswer(c),false)
 assert.equal(owner.release(outgoing),true)
 assert.equal(owner.current(),'whatsapp')
 await w.control('hangup')
 assert.equal(owner.current(),null)
})

test('reverse source is available only on a confirmed held single inbound call',async()=>{
 const {workspace:w,owner,legs}=fixture()
 await w.answer({...a,contact:'customer'})
 assert.equal(w.heldSource(),null)
 await w.control('hold')
 const source=w.heldSource();assert.equal(source.name,'a');assert.equal(source.token,'a'.repeat(64))
 assert.equal(source.contact,'customer');assert.equal(owner.owns(source.owner),true)
 legs[0].holdBlocked.value=true;assert.equal(w.heldSource(),null)
 legs[0].holdBlocked.value=false
 const sibling=owner.join(source.owner);assert.ok(sibling)
 assert.equal(w.heldSource(),null);assert.equal(w.canHoldAnswer(b),false)
 await w.control('hangup')
 assert.equal(owner.owns(sibling),true);assert.equal(owner.count(),1)
 owner.release(sibling);assert.equal(owner.current(),null)
})
