import {test} from 'node:test'
import assert from 'node:assert/strict'
import {createMediaOwner} from '../src/utils/callMediaOwner.js'
import {applyVoiceAudioGate,voiceAudioPaused,holdOperationConfirmed} from '../src/utils/voiceMediaGate.js'
function audio(){const t={enabled:true};return {t,getAudioTracks:()=>[t]}}
test('cross transport microphone ownership is exclusive until the exact owner releases',()=>{
 const owner=createMediaOwner(),a=owner.claim('internal')
 assert.ok(a);assert.equal(owner.current(),'internal');assert.equal(owner.claim('whatsapp'),null)
 assert.equal(owner.release({...a}),false);assert.equal(owner.release(a),true)
 const b=owner.claim('whatsapp');assert.ok(b);assert.equal(owner.release(a),false);assert.equal(owner.owns(b),true)
 assert.equal(owner.release(b),true);assert.equal(owner.current(),null)
})
test('invalid claim kind cannot acquire media',()=>{const o=createMediaOwner();assert.equal(o.claim('other'),null);assert.equal(o.current(),null)})
test('WhatsApp gate pauses both directions while held, pending or uncertain',()=>{
 const local=audio(),remote=audio()
 for(const row of [null,{status:'Held'},{status:'Queued'},{status:'Completed'}]){
  applyVoiceAudioGate(local,remote,row,false);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,false)
 }
 applyVoiceAudioGate(local,remote,{status:'Connected'},false,true);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,false)
 applyVoiceAudioGate(local,remote,{status:'Connected'},true);assert.equal(local.t.enabled,false);assert.equal(remote.t.enabled,true)
 applyVoiceAudioGate(local,remote,{status:'Connected'},false);assert.equal(local.t.enabled,true);assert.equal(remote.t.enabled,true)
})
test('resume or hold needs explicit expected state',()=>{
 assert.equal(holdOperationConfirmed({status:'Held'},'hold'),true)
 assert.equal(holdOperationConfirmed({status:'Connected'},'resume'),true)
 assert.equal(holdOperationConfirmed({status:'Connected'},'hold'),false)
 assert.equal(holdOperationConfirmed({status:'Completed'},'resume'),false)
 assert.equal(holdOperationConfirmed(null,'resume'),false)
})

test('promotion replaces exact sole internal claim without a microphone ownership gap',()=>{
 const o=createMediaOwner(),a=o.claim('internal'),b=o.joinInternal(a)
 assert.equal(o.promote(a),null);o.release(b)
 assert.equal(o.promote({...a}),null)
 const c=o.promote(a);assert.equal(c.kind,'conference');assert.equal(o.owns(a),false);assert.equal(o.owns(c),true);assert.equal(o.count(),1)
 assert.equal(o.claim('whatsapp'),null);assert.equal(o.release(a),false);assert.equal(o.release(c),true)
})
