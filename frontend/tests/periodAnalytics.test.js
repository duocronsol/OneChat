import test from 'node:test'
import assert from 'node:assert/strict'
import {mergeAnalytics,appendPeriod} from '../src/utils/periodAnalytics.js'
test('weighted averages use authorized samples, not rounded page averages',()=>{
 const a={total:1,agent_connected:1,samples:{wait_count:1,wait_sum:60,duration_count:1,duration_sum:120},daily:[{day:'2026-12-01',total:1,connected:1,missed:0}]}
 const b={total:3,agent_connected:2,missed:1,samples:{wait_count:2,wait_sum:30,duration_count:2,duration_sum:90},daily:[{day:'2026-12-01',total:3,connected:2,missed:1}]}
 const out=mergeAnalytics(a,b)
 assert.equal(out.average_wait_seconds,30);assert.equal(out.average_duration_seconds,70);assert.equal(out.answer_rate,75)
 assert.deepEqual(out.daily,[{day:'2026-12-01',total:4,connected:3,missed:1}])
})
test('empty scan does not imply measured zero duration',()=>{
 const out=mergeAnalytics();assert.equal(out.average_wait_seconds,null);assert.equal(out.average_duration_seconds,null)
})
test('transport pages are accumulated without double counting other transports',()=>{
 let r={transports:{},total:{}}
 r=appendPeriod(r,{direction:'Inbound',summary:{total:2,agent_connected:1}})
 r=appendPeriod(r,{direction:'Internal',summary:{total:3,agent_connected:3}})
 assert.equal(r.total.total,5);assert.equal(r.transports.Inbound.total,2);assert.equal(r.transports.Internal.total,3)
})
