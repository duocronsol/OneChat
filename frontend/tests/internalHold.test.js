import {test} from 'node:test'
import assert from 'node:assert/strict'
import {holdPaused,applyAudioGate,mergeHold,transferFenced,transferredCall} from '../src/utils/internalHold.js'
function audio(){const t={enabled:true};return {t,getAudioTracks:()=>[t]}}
test('hold pauses both directions, mute survives resume',()=>{
 const local=audio(),remote=audio()
 applyAudioGate(local,remote,{self_held:true},false);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,false)
 applyAudioGate(local,remote,{peer_held:true},false);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,false)
 applyAudioGate(local,remote,{},true);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,true)
 applyAudioGate(local,remote,{},false);assert.equal(local.t.enabled,true)
})
test('uncertain request stays silent',()=>{const a=audio(),b=audio();applyAudioGate(a,b,{},false,true);assert.equal(a.t.enabled,false);assert.equal(b.t.enabled,false);assert.equal(holdPaused({},true),true)})
test('stale poll does not overwrite acknowledged hold',()=>{
 const row={name:'a',status:'Connected',hold_revision:3,self_held:true,peer_held:false}
 const next={name:'a',status:'Connected',hold_revision:2,self_held:false,peer_held:false,extra:1}
 assert.deepEqual(mergeHold(row,next),{...next,hold_revision:3,self_held:true})
 assert.equal(mergeHold(row,{...next,hold_revision:4,self_held:false}).self_held,false)
 assert.equal(mergeHold(row,{...next,status:'Completed'}).status,'Completed')
 assert.equal(mergeHold(row,{...next,name:'b'}).name,'b')
})

test('transfer controls remain fenced only for durable transition phases',()=>{
  for(const status of ['Commit','Adopt','Closing'])assert.equal(transferFenced({internal_transfer:{status}}),true)
  for(const status of ['Offered','Cancelled','Completed',undefined])assert.equal(transferFenced({internal_transfer:{status}}),false)
  assert.equal(transferFenced(null),false)
})
test('call adoption requires the exact original identity and signed anchor confirmation',()=>{
 const current={name:'old'},next={name:'new',transfer_from:'old',anchored:true,status:'Connected',anchor_confirmed:true}
 assert.equal(transferredCall(current,next),true)
 for(const change of [{name:'old'},{transfer_from:'other'},{anchored:false},{status:'Connecting'},{anchor_confirmed:false}])assert.equal(transferredCall(current,{...next,...change}),false)
})
