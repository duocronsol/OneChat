import { test } from 'node:test'
import assert from 'node:assert/strict'
import { gatherVoiceIce, hasCandidate } from '../src/composables/voiceIce.js'

class FakePeer extends EventTarget {
  iceGatheringState = 'gathering'
  localDescription = { sdp: 'v=0\r\n' }
  candidate() {
    this.localDescription.sdp += 'a=candidate:1 1 udp 1 host.local 1234 typ host\r\n'
    this.dispatchEvent(new Event('icecandidate'))
  }
  complete() {
    this.iceGatheringState = 'complete'
    this.dispatchEvent(new Event('icegatheringstatechange'))
  }
}

test('slow STUN must not block an offer with a host candidate', async () => {
  const peer = new FakePeer()
  peer.candidate()
  await gatherVoiceIce(peer, new AbortController().signal, { budgetMs: 100, graceMs: 5 })
  assert.equal(peer.iceGatheringState, 'gathering')
  assert.equal(hasCandidate(peer), true)
})

test('candidate arriving near timeout may proceed', async () => {
  const peer = new FakePeer()
  const result = gatherVoiceIce(peer, new AbortController().signal, { budgetMs: 30, graceMs: 100 })
  peer.candidate()
  await result
})

test('no candidate is an explicit network error', async () => {
  const peer = new FakePeer()
  await assert.rejects(gatherVoiceIce(peer, new AbortController().signal, { budgetMs: 5 }), /No usable network candidate/)
})

test('abort prevents starting or finishing the attempt', async () => {
  const peer = new FakePeer()
  const controller = new AbortController()
  const result = gatherVoiceIce(peer, controller.signal, { budgetMs: 50 })
  controller.abort()
  await assert.rejects(result, /cancelled/)
  await assert.rejects(gatherVoiceIce(peer, controller.signal), /cancelled/)
})

test('relay configured allows gathering to complete', async () => {
  const peer = new FakePeer()
  peer.candidate()
  let finished = false
  const result = gatherVoiceIce(peer, new AbortController().signal, { relayConfigured: true, budgetMs: 100, graceMs: 1 }).then(() => { finished = true })
  await new Promise(resolve => setTimeout(resolve, 10))
  assert.equal(finished, false)
  peer.complete()
  await result
})

test('complete but empty gathering must fail', async () => {
  const peer = new FakePeer()
  peer.complete()
  await assert.rejects(gatherVoiceIce(peer, new AbortController().signal), /No usable network candidate/)
})
