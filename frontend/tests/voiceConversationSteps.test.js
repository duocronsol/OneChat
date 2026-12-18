import assert from 'node:assert/strict'
import test from 'node:test'
import { VOICE_CATALOG, isVoiceType } from '../src/components/FlowBuilder/voiceCatalog.js'
const defs = Object.fromEntries(VOICE_CATALOG.map(node => [node.type,node]))
test('all eight conversation voice steps are discoverable and channel scoped', () => {
  for (const name of ['create','select','subject','assign','split','link','resolve','selection']) {
    const item = defs['voice_issue_'+name]
    assert.ok(item && item.voiceOnly && item.whatsappOnly && isVoiceType(item.type))
    assert.ok(item.outputs.some(output => output.id === 'error'))
    if (name !== 'selection') assert.deepEqual(item.outputs.map(output => output.id), ['default','error'])
  }
  assert.deepEqual(defs.voice_issue_selection.outputs.map(output => output.id),['existing','new','error'])
})
test('conversation reference field uses a bounded literal prompt, no user record IDs', () => {
  const fields = defs.voice_issue_select.fields
  assert.equal(fields.find(field => field.key === 'mode').default,'reference')
  assert.ok(fields.find(field => field.key === 'prompt').default.includes('eight-digit'))
  assert.equal(fields.find(field => field.key === 'subject').depends({mode:'reference'}),false)
  assert.equal(fields.find(field => field.key === 'subject').depends({mode:'subject'}),true)
})
test('continuation picks a published chat flow and cannot continue live voice edges', () => {
  assert.equal(defs.voice_continue_flow.fields[0].type,'chat_flow')
  assert.deepEqual(defs.voice_continue_flow.outputs,[])
  assert.ok(!defs.invite_customer_call.voiceOnly)
  assert.ok(defs.voice_transfer_user.fields.some(field => field.key === 'assign_on_connect'))
})
