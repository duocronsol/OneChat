import { test } from 'node:test'
import assert from 'node:assert/strict'
import { createMixedCall } from '../src/utils/mixedCall.js'
import { createMediaOwner } from '../src/utils/callMediaOwner.js'
const ref=value=>({value})
const row={name:'incoming',account:'workline',contact:'B',can_hold_outbound_answer:true}
function fixture(){
 const effects=[]
 const inbound={active:ref(null),background:ref(null),busy:ref(false),
  async answerAfterOutbound(r,source){effects.push(['answer',r.name,source.name]);inbound.active.value={...r,status:'Connected'};return true},
  async control(op){effects.push(['incoming',op]);inbound.active.value={...inbound.active.value,status:op==='hold'?'Held':'Connected'};return true}}
 const outbound={active:ref({name:'outgoing',contact:'A',account:'workline',status:'Connected'}),busy:ref(false),commanding:ref(false),connection:ref('connected'),
  async control(op){effects.push(['outgoing',op]);outbound.active.value={...outbound.active.value,status:op==='hold'?'Held':'Connected'};return true},
  heldSource(){return outbound.active.value?.status==='Held'?{name:'outgoing',token:'exact',owner:{}}:null}}
 return {inbound,outbound,effects,w:createMixedCall({ref,inbound,outbound})}
}
test('only exact workline personal offer can join an outgoing call',()=>{
 const {w,outbound}=fixture()
 assert.equal(w.canHoldAnswer(row),true)
 for(const r of [{...row,account:'other'},{...row,contact:'A'},{...row,can_hold_outbound_answer:false}])assert.equal(w.canHoldAnswer(r),false)
 outbound.connection.value='connecting';assert.equal(w.canHoldAnswer(row),false)
})
test('hold outgoing then answer, swap both ways, never admit a third',async()=>{
 const {w,inbound,outbound,effects}=fixture()
 assert.equal(await w.holdAndAnswer(row),true)
 assert.deepEqual(effects,[['outgoing','hold'],['answer','incoming','outgoing']])
 assert.equal(w.canHoldAnswer({...row,name:'third'}),false)
 assert.equal(await w.swap(),true)
 assert.equal(outbound.active.value.status,'Connected')
 assert.equal(inbound.active.value.status,'Held')
 assert.deepEqual(effects.slice(-2),[['incoming','hold'],['outgoing','resume']])
 assert.equal(await w.swap(),true)
 assert.deepEqual(effects.slice(-2),[['outgoing','hold'],['incoming','resume']])
})
test('failed hold does not answer and failed second reservation preserves held call',async()=>{
 const {w,outbound,inbound,effects}=fixture()
 const hold=outbound.control
 outbound.control=async()=>false
 await assert.rejects(w.holdAndAnswer(row));assert.equal(effects.length,0)
 outbound.control=hold
 inbound.answerAfterOutbound=async()=>{throw Error('reservation expired')}
 await assert.rejects(w.holdAndAnswer(row));assert.equal(outbound.active.value.status,'Held')
 assert.equal(effects.length,1);assert.equal(w.switching.value,false)
})
test('late hold after source replaced never accepts another caller',async()=>{
 const {w,outbound,effects}=fixture()
 let finish
 outbound.control=()=>new Promise(resolve=>{finish=resolve})
 const pending=w.holdAndAnswer(row)
 outbound.active.value={name:'other',status:'Held'}
 finish(true)
 await assert.rejects(pending)
 assert.equal(effects.length,0)
})
test('failed swap leaves both held and reports failure',async()=>{
 const {w,inbound,outbound}=fixture()
 await w.holdAndAnswer(row)
 outbound.control=async()=>false
 assert.equal(await w.swap(),false)
 assert.equal(inbound.active.value.status,'Held')
 assert.equal(outbound.active.value.status,'Held')
 assert.ok(w.error.value)
})
test('sibling media claim is exact, two only, and survives independent release',()=>{
 const m=createMediaOwner(),a=m.claim('whatsapp')
 assert.equal(m.join({...a}),null)
 const b=m.join(a);assert.ok(b);assert.equal(m.count(),2)
 assert.equal(m.join(a),null);assert.equal(m.claim('internal'),null)
 assert.equal(m.release(a),true);assert.equal(m.owns(b),true)
 assert.equal(m.claim('whatsapp'),null)
 assert.equal(m.release(b),true);assert.equal(m.current(),null)
 const i=m.claim('internal');assert.equal(m.join(i),null)
})

const permitted={can_call:true,outbound_ready:true,mixed_ready:true,account:'workline'}
function reverseFixture(){
 const f=fixture()
 f.outbound.active.value=null
 f.inbound.active.value={...row,status:'Connected'}
 f.inbound.state=ref('connected');f.inbound.holdBlocked=ref(false)
 f.inbound.heldSource=()=>f.inbound.active.value?.status==='Held'?{name:row.name,account:row.account,contact:row.contact,token:'exact',owner:{}}:null
 f.outbound.start=async(contact,source)=>{f.effects.push(['dial',contact,source.name,source.token]);f.outbound.active.value={name:'outgoing',contact,account:'workline',status:'Connected'};return true}
 return f
}
test('reverse dialing requires fresh eligible permission, matching workline and different customer',()=>{
 const {w,inbound}=reverseFixture()
 assert.equal(w.canHoldDial('A',permitted),true)
 for(const p of [{...permitted,mixed_ready:false},{...permitted,outbound_ready:false},{...permitted,can_call:false},{...permitted,account:'other'},null])assert.equal(w.canHoldDial('A',p),false)
 assert.equal(w.canHoldDial('B',permitted),false)
 inbound.background.value={name:'third'};assert.equal(w.canHoldDial('A',permitted),false)
 inbound.background.value=null;inbound.holdBlocked.value=true;assert.equal(w.canHoldDial('A',permitted),false)
})
test('reverse dialing holds incoming then joins exact claim and swaps both directions',async()=>{
 const {w,inbound,outbound,effects}=reverseFixture()
 assert.equal(await w.holdAndDial('A',permitted),true)
 assert.deepEqual(effects,[['incoming','hold'],['dial','A','incoming','exact']])
 assert.equal(inbound.active.value.status,'Held')
 assert.equal(w.canHoldDial('C',permitted),false)
 assert.equal(await w.swap(),true)
 assert.equal(inbound.active.value.status,'Connected');assert.equal(outbound.active.value.status,'Held')
 assert.equal(await w.swap(),true)
 assert.equal(inbound.active.value.status,'Held');assert.equal(outbound.active.value.status,'Connected')
})
test('reverse failure holds original, never automatically resumes or dials',async()=>{
 const {w,inbound,outbound,effects}=reverseFixture()
 const hold=inbound.control
 inbound.control=async()=>false
 await assert.rejects(w.holdAndDial('A',permitted));assert.equal(effects.length,0)
 inbound.control=hold;outbound.start=async()=>false
 await assert.rejects(w.holdAndDial('A',permitted));assert.equal(inbound.active.value.status,'Held')
 assert.deepEqual(effects,[['incoming','hold']]);assert.equal(w.switching.value,false)
})
test('reverse late hold cannot dial after original is replaced',async()=>{
 const {w,inbound,effects}=reverseFixture()
 let finish
 inbound.control=()=>new Promise(resolve=>{finish=resolve})
 const pending=w.holdAndDial('A',permitted)
 inbound.active.value={name:'replacement',status:'Held'};finish(true)
 await assert.rejects(pending);assert.equal(effects.length,0)
})
