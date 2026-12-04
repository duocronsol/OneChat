import {test} from 'node:test'
import assert from 'node:assert/strict'
import {recordingType,recordingExtension,MAX_ATTACHMENT_BYTES,RECORDING_LIMIT_SECONDS,encodeAttachment} from '../src/utils/internalAttachment.js'
test('prefers supported Opus and maps supported browser containers',()=>{
  assert.equal(recordingType({isTypeSupported:t=>t==='audio/ogg;codecs=opus'}),'audio/ogg;codecs=opus')
  assert.equal(recordingType({isTypeSupported:()=>false}),'')
  assert.equal(recordingExtension('audio/mp4'),'m4a')
  assert.equal(recordingExtension('video/webm'),null)
})
test('bounded file and microphone policy',async()=>{
  assert.equal(RECORDING_LIMIT_SECONDS,60)
  assert.equal(MAX_ATTACHMENT_BYTES,4194304)
  await assert.rejects(encodeAttachment({size:MAX_ATTACHMENT_BYTES+1}))
  await assert.rejects(encodeAttachment({size:0}))
})
