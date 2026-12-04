import {test} from 'node:test'
import assert from 'node:assert/strict'
import {testRelay} from '../src/utils/relayProbe.js'
import {readinessLabel,relayCandidate,browserVoiceSupport} from '../src/utils/internalCallReadiness.js'
const config=()=>({state:'configured',ice_servers:[{urls:['turn:example.invalid'],username:'temporary',credential:'temporary'}]})
function fake(sdp){
  let closed=0,channelClosed=0,options
  class Peer {
    constructor(args){options=args}
    createDataChannel(){return {close:()=>channelClosed++}}
    async createOffer(){return {type:'offer',sdp}}
    async setLocalDescription(desc){this.localDescription=desc}
    close(){closed++}
  }
  return {scope:{isSecureContext:true,RTCPeerConnection:Peer},out:()=>({closed,channelClosed,options})}
}
test('relay diagnostics do not run on unsupported browser',async()=>{
  assert.equal(await testRelay(()=>{throw Error('must not fetch')},new AbortController().signal,{}),'unsupported')
})
test('relay allocation only accepts relay candidates and always closes resources',async()=>{
  for(const type of ['relay','host']){
    const f=fake('a=candidate:1 1 udp 1 192.0.2.1 1234 typ '+type+'\r\n')
    const result=await testRelay(config,new AbortController().signal,f.scope,async()=>{})
    assert.equal(result,type==='relay'?'allocated':'no_relay')
    assert.equal(f.out().closed,1)
    assert.equal(f.out().channelClosed,1)
    assert.equal(f.out().options.iceTransportPolicy,'relay')
  }
})
test('abort and unavailable relay never open a peer',async()=>{
  const f=fake('')
  const c=new AbortController();c.abort()
  assert.equal(await testRelay(config,c.signal,f.scope),'cancelled')
  assert.equal(await testRelay(()=>({state:'relay_missing',ice_servers:[]}),new AbortController().signal,f.scope),'relay_missing')
  assert.equal(f.out().closed,0)
})
test('failure closes peer and keeps configuration details out of result',async()=>{
  const f=fake('')
  assert.equal(await testRelay(config,new AbortController().signal,f.scope,async()=>{throw Error('secret detail')}),'failed')
  assert.equal(f.out().closed,1)
})
test('reason labels and capability checks fail closed',()=>{
  assert.match(readinessLabel('relay_missing'),/TURN/)
  assert.match(readinessLabel('unexpected'),/Could not check/)
  assert.equal(relayCandidate(''),false)
  assert.equal(browserVoiceSupport({}),false)
})
