import test from 'node:test'
import assert from 'node:assert/strict'
import {awaitMobileCandidate} from '../src/utils/mobileCandidate.js'
test('browser only becomes active on a confirmed ordinary connected call',async()=>{
  let calls=0,now=0
  const out=await awaitMobileCandidate({poll:async()=>++calls===1?{status:'waiting'}:{status:'connected',call:{name:'parent',status:'Connected'}},alive:()=>true,deadline:10,clock:()=>now,delay:async()=>{now++}})
  assert.equal(out.name,'parent');assert.equal(calls,2)
})
test('losing browser does not claim or terminate a handset call',async()=>{
  const out=await awaitMobileCandidate({poll:async()=>({status:'lost'}),alive:()=>true,deadline:10,clock:()=>0})
  assert.equal(out,null)
})
test('cancelled in-flight response cannot become active',async()=>{
  let alive=true
  const out=await awaitMobileCandidate({poll:async()=>{alive=false;return {status:'connected',call:{status:'Connected'}}},alive:()=>alive,deadline:10,clock:()=>0})
  assert.equal(out,null)
})
test('hard deadline prevents unbounded polling',async()=>{
  let calls=0,now=0
  const out=await awaitMobileCandidate({poll:async()=>{calls++;return {status:'waiting'}},alive:()=>true,deadline:3,clock:()=>now,delay:async()=>{now++}})
  assert.equal(calls,3);assert.equal(out,null)
})
