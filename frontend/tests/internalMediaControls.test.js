import {test} from 'node:test'
import assert from 'node:assert/strict'
import {audioConstraints,audioDevices,replaceMicrophone,elapsedLabel} from '../src/utils/internalMediaControls.js'
test('exact device selection is local and audio only',()=>{
 assert.deepEqual(audioConstraints('abc').audio.deviceId,{exact:'abc'})
 assert.equal(audioConstraints('').audio.deviceId,undefined)
 assert.equal(audioConstraints('abc').video,false)
})
test('only relevant labeled devices are shown',()=>{
 assert.deepEqual(audioDevices([{kind:'audioinput',deviceId:'a',label:''},{kind:'videoinput',deviceId:'v'},{kind:'audioinput',deviceId:''}], 'audioinput'),[{id:'a',label:'Microphone 1'}])
})
test('duration stays nonnegative and handles minute rollover',()=>{
 assert.equal(elapsedLabel(-1),'00:00');assert.equal(elapsedLabel(61),'01:01')
})
function fixture({fail=false,current=()=>true,muted=()=>true}={}){
 const old={kind:'audio',stop(){this.stopped=true}}
 const next={kind:'audio',stop(){this.stopped=true}}
 const stream={tracks:[old],getAudioTracks(){return [...this.tracks]},removeTrack(t){this.tracks=this.tracks.filter(x=>x!==t)},addTrack(t){this.tracks.push(t)}}
 const sender={track:old,async replaceTrack(t){if(fail)throw Error('failed');this.track=t}}
 return {old,next,stream,sender,args:{mediaDevices:{async getUserMedia(){return {getAudioTracks:()=>[next],getTracks:()=>[next]}}},peer:{getSenders:()=>[sender]},stream,deviceId:'a',muted,isCurrent:current}}
}
test('successful swap retains mute and releases old mic',async()=>{
 const f=fixture();await replaceMicrophone(f.args);assert.equal(f.next.enabled,false);assert.equal(f.old.stopped,true);assert.equal(f.sender.track,f.next);assert.deepEqual(f.stream.tracks,[f.next]);assert.equal(f.next.stopped,undefined)
})
test('failed replacement releases new mic and preserves original',async()=>{
 const f=fixture({fail:true});await assert.rejects(replaceMicrophone(f.args));assert.equal(f.next.stopped,true);assert.equal(f.old.stopped,undefined);assert.equal(f.sender.track,f.old)
})
test('stale call releases newly acquired device without changing sender',async()=>{
 const f=fixture({current:()=>false});await assert.rejects(replaceMicrophone(f.args));assert.equal(f.next.stopped,true);assert.equal(f.sender.track,f.old)
})
test('mute change during replacement is respected',async()=>{
 let muted=false;const f=fixture({muted:()=>muted});f.sender.replaceTrack=async t=>{f.sender.track=t;muted=true};await replaceMicrophone(f.args);assert.equal(f.next.enabled,false)
})
