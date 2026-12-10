import test from 'node:test'
import assert from 'node:assert/strict'
import {createMediaOwner} from '../src/utils/callMediaOwner.js'
test('explicit internal to external join is exact and bounded to two',()=>{
 const m=createMediaOwner(),a=m.claim('internal')
 assert.equal(m.join(a),null)
 assert.equal(m.join({},'whatsapp'),null)
 const b=m.join(a,'whatsapp')
 assert.equal(b.kind,'whatsapp')
 assert.equal(m.join(b,'internal'),null)
 m.release(b);m.release(a);assert.equal(m.count(),0)
})
test('external to internal join retains independent ownership',()=>{
 const m=createMediaOwner(),a=m.claim('whatsapp'),b=m.join(a,'internal')
 assert.equal(b.kind,'internal')
 assert.ok(m.release(a));assert.ok(m.owns(b))
 assert.equal(m.claim('whatsapp'),null)
 m.release(b);assert.ok(m.claim('whatsapp'))
})
test('explicit internal consultation joins exact owner and prevents third leg',()=>{
 const m=createMediaOwner(),a=m.claim('internal')
 assert.equal(m.joinInternal({kind:'internal'}),null)
 const b=m.joinInternal(a);assert.equal(b.kind,'internal')
 assert.equal(m.joinInternal(a),null);assert.equal(m.join(b,'whatsapp'),null)
 m.release(a);assert.ok(m.owns(b));assert.equal(m.claim('internal'),null)
 m.release(b);assert.equal(m.count(),0)
})
