import {test} from 'node:test'
import assert from 'node:assert/strict'
import {waitingCalls,waitingOnly} from '../src/utils/waitingCall.js'
test('direct busy offers are visible but never answerable until server grants capacity',()=>{
 const busy={name:'a',status:'Queued',waiting_for_you:true,can_answer:false,wait_seconds:10}
 const free={name:'b',status:'Ringing',can_answer:true,wait_seconds:1}
 assert.deepEqual(waitingCalls([busy,free,{name:'c',status:'Queued'},{...busy,name:'d',status:'Missed'}]).map(x=>x.name),['b','a'])
 assert.equal(waitingOnly(busy,false),true)
 assert.equal(waitingOnly(free,true),true)
 assert.equal(waitingOnly(free,false),false)
})
