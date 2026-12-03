import { EventEmitter } from 'node:events'
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { testRealtime } from '../src/data/deviceProbe.js'
const peer = () => Object.assign(new EventEmitter(), {connected:true})
test('matching nonce proves receipt and removes listeners', async () => {
  const s=peer()
  const result=await testRealtime(s, async nonce => {s.emit('onechat_device_probe',{nonce:'different'});s.emit('onechat_device_probe',{nonce})}, 'expected',50)
  assert.equal(result,'received')
  assert.equal(s.listenerCount('onechat_device_probe'),0)
  assert.equal(s.listenerCount('disconnect'),0)
})
test('RPC success alone is not proof', async () => {
  const s=peer()
  assert.equal(await testRealtime(s,async()=>{},'expected',5),'timeout')
  assert.equal(s.listenerCount('onechat_device_probe'),0)
})
test('disconnect and rejected request stop the probe', async () => {
  const s=peer()
  assert.equal(await testRealtime(s,async()=>{s.emit('disconnect')},'expected',50),'disconnected')
  assert.equal(await testRealtime(s,async()=>{throw Error('failed')},'expected',50),'request_failed')
  s.connected=false
  assert.equal(await testRealtime(s,()=>{throw Error('must not call')},'expected',50),'disconnected')
})
