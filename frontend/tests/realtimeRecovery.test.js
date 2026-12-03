import { test } from 'node:test'
import assert from 'node:assert/strict'
import { mergeRecentMessages } from '../src/data/realtimeRecovery.js'
const row = (name, creation, extra={}) => ({ name, creation, ...extra })
test('reconciliation preserves older pages, concurrent new messages and pending sends', () => {
  const previous=[row('old','01'),row('same','02',{status:'Sent'}),row('newer','04'),row('pending','05',{pending:true})]
  const next=mergeRecentMessages([row('same','02',{status:'Read'}),row('new','03')],previous,true)
  assert.deepEqual(next.map(r=>r.name),['old','same','new','newer','pending'])
  assert.equal(next[1].status,'Read')
})
test('authoritative full recent page removes missing previous records in range', () => {
  const next=mergeRecentMessages([row('existing','02'),row('latest','04')],[row('removed','03'),row('older','01')],false)
  assert.deepEqual(next.map(r=>r.name),['existing','latest'])
})
test('note and message keys do not collide', () => {
  assert.equal(mergeRecentMessages([row('same','01'),row('same','01',{kind:'note'})],[],false).length,2)
})
test('empty snapshot preserves pending only', () => {
  assert.deepEqual(mergeRecentMessages([],[row('old','01'),row('pending','02',{pending:true})],false).map(r=>r.name),['pending'])
})
