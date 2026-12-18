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

test('internal picker accepts arbitrary extensions; preview remains allowlisted',async()=>{
  const {readFile}=await import('node:fs/promises')
  const composer=await readFile(new URL('../src/pages/InternalConversations.vue',import.meta.url),'utf8')
  const preview=await readFile(new URL('../src/components/Inbox/InternalAttachment.vue',import.meta.url),'utf8')
  assert.match(composer,/ref="fileInput" type="file" class="hidden" @change="chooseFile"/)
  assert.match(preview,/previewTypes\.has\(props\.attachment\.mime\)/)
  assert.match(preview,/download\?'application\/octet-stream':r\.mime/)
})

test('read acknowledgements invalidate pending alert snapshots without invalidating on new internal activity',async()=>{
  const {readFile}=await import('node:fs/promises')
  const inbox=await readFile(new URL('../src/data/inbox.js',import.meta.url),'utf8')
  const notifications=await readFile(new URL('../src/data/notifications.js',import.meta.url),'utf8')
  assert.match(inbox,/socket\.on\('onechat_internal_read', invalidateInternalAlerts\)/)
  assert.match(inbox,/socket\.on\('onechat_issue_read', invalidateReplyAlerts\)/)
  assert.match(notifications,/epoch!==replyEpoch/)
  assert.match(notifications,/epoch!==internalEpoch/)
})
