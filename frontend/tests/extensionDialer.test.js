import test from 'node:test'
import assert from 'node:assert/strict'
import { normalizeExtension, exactExtension, extensionMatches } from '../src/utils/extensionDialer.js'
const agents = [{extension:'2345',self:true},{extension:'2346'},{extension:'8123'},{extension:null}]
test('accepts only four ASCII digits', () => {
  assert.equal(normalizeExtension(' 2a3-45#6'), '2345')
  assert.equal(normalizeExtension(null), '')
  assert.equal(normalizeExtension('１２３４'), '')
})
test('prefix lookup never exposes unassigned rows', () => {
  assert.deepEqual(extensionMatches(agents,'234'),agents.slice(0,2))
  assert.deepEqual(extensionMatches(agents,''),[])
  assert.deepEqual(extensionMatches(agents,'9'),[])
})
test('exact match requires valid complete extension', () => {
  assert.equal(exactExtension(agents,'2345'),agents[0])
  for (const number of ['234','9000','1000','2347','']) assert.equal(exactExtension(agents,number),null)
})
