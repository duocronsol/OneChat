import test from 'node:test'
import assert from 'node:assert/strict'
import {conferenceAudioGate,conferenceTargetOptions} from '../src/utils/conferenceAudio.js'
import {createMediaOwner} from '../src/utils/callMediaOwner.js'
import {activeLegCount} from '../src/utils/activeCallWorkspace.js'
test('conference audio is muted before consent, after hold and on uncertain state',()=>{
 const a={enabled:true},b={enabled:true},local={getAudioTracks:()=>[a]},remote={getAudioTracks:()=>[b]}
 conferenceAudioGate(local,remote,{status:'Connecting',room_status:'Open'});assert.equal(a.enabled,false);assert.equal(b.enabled,false)
 const row={status:'Connected',room_status:'Open',muted:true};conferenceAudioGate(local,remote,row);assert.equal(a.enabled,false);assert.equal(b.enabled,true)
 conferenceAudioGate(local,remote,{...row,muted:false});assert.equal(a.enabled,true);assert.equal(b.enabled,true)
 conferenceAudioGate(local,remote,{...row,held:true});assert.equal(a.enabled,false);assert.equal(b.enabled,false)
 conferenceAudioGate(local,remote,row,true);assert.equal(a.enabled,false);assert.equal(b.enabled,false)
})
test('conference owns the browser microphone exclusively and counts once',()=>{
 const m=createMediaOwner(),c=m.claim('conference');assert.ok(c)
 assert.equal(m.claim('internal'),null);assert.equal(m.join(c,'whatsapp'),null)
 assert.equal(activeLegCount({conference:{name:'a'},internal:{name:'a'}}),2)
 m.release(c);assert.ok(m.claim('whatsapp'))
})
test('conference roster excludes self and previously invited users',()=>{
 const rows=[{user:'a',self:true},{user:'b'},{user:'c'}]
 assert.deepEqual(conferenceTargetOptions(rows,[{user:'b'}]),[{user:'c'}])
})
