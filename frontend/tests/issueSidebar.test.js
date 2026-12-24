import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import test from 'node:test'
const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')
test('contact and issue share one ordered toolbar and native controls', () => {
  const issue = read('../src/pages/IssueWorkspace.vue')
  const contact = read('../src/components/Inbox/Thread.vue')
  const toolbar = read('../src/components/Inbox/ConversationToolbar.vue')
  const slots = [...toolbar.matchAll(/<slot name="([^"]+)"/g)].map((m) => m[1])
  assert.deepEqual(slots, [
    'presence',
    'calling',
    'search',
    'activity',
    'actions',
    'followup',
    'labels',
    'assistant',
    'flow',
    'status',
    'more',
    'details',
    'refresh',
  ])
  for (const source of [issue, contact]) {
    for (const control of [
      'ConversationToolbar',
      'ConversationStatusButton',
      'OutboundPermission',
      'FollowUpMenu',
      'ConversationActions',
      'ConversationSearchButton',
      'LabelPicker',
    ])
      assert.ok(source.includes('<' + control), control)
  }
  assert.ok(issue.includes(':issue="selected"'))
})
test('toolbar actions do not replace customer or history sidebar', () => {
  const issue = read('../src/pages/IssueWorkspace.vue')
  const sidebar = issue.slice(issue.search(/<aside\s+v-if="detail && showDetails/), issue.indexOf('</aside>'))
  for (const control of ['IssueCustomerContext', 'IssueHistoryPanel']) assert.ok(sidebar.includes('<' + control))
  for (const mode of ['related', 'new_conversation', 'flows', 'notes', 'calls', 'split']) {
    assert.ok(issue.includes("actionMode === '" + mode + "'"), mode)
    assert.ok(!sidebar.includes("actionMode === '" + mode + "'"), mode)
  }
  assert.ok(issue.includes('v-model:open="actionOpen"'))
  assert.ok(issue.includes('<ResolveDialog'))
  assert.match(issue, /api\s*\+\s*'resolve_rules'/)
  assert.ok(issue.includes('@confirm="confirmResolution"'))
  assert.ok(!sidebar.includes('<ResolveDialog'))
  assert.ok(issue.includes("actionMode === 'split' && !item.kind"))
  assert.ok(issue.includes('@select="select"'))
  assert.ok(issue.includes('const props = defineProps({ compact: Boolean })'))
})
test('issue control adapters use issue-specific routes, not legacy writes', () => {
  const labels = read('../src/components/Labels/LabelChecklist.vue')
  const follow = read('../src/components/Inbox/FollowUpMenu.vue')
  const call = read('../src/components/Inbox/OutboundPermission.vue')
  const assistant = read('../src/components/Inbox/IssueAssistantDialog.vue')
  assert.ok(labels.includes("props.issue) emit('completed', await call('onechat.inbox.issue_workspace.set_labels'"))
  for (const endpoint of ['snooze', 'add_followup']) assert.ok(follow.includes('onechat.inbox.issue_workspace.' + endpoint))
  assert.ok(call.includes('onechat.inbox.issue_workspace.invite_call'))
  assert.ok(call.includes('props.issue?{issue:props.issue}'))
  assert.ok(assistant.includes('onechat.inbox.issue_workspace.assistant_ask'))
  assert.ok(!assistant.includes('onechat.assistant.api.ask'))
})
test('customer and historical panels use issue-scoped endpoints only, with stale response guards', () => {
  const customer = read('../src/components/Inbox/IssueCustomerContext.vue')
  const history = read('../src/components/Inbox/IssueHistoryPanel.vue')
  for (const source of [customer, history]) {
    assert.ok(source.includes('name:props.issue'))
    assert.ok(source.includes('onBeforeUnmount'))
    assert.ok(source.includes('generation'))
    assert.ok(!source.includes('onechat.integrations.'))
  }
  assert.ok(customer.includes("section:'tasks'"))
  assert.ok(history.includes('conversation_history'))
})

test('ratings investigation uses scoped report and exact conversation link', () => {
  const ratings = read('../src/pages/CustomerRatings.vue')
  const nav = read('../src/data/navigation.js')
  const router = read('../src/router.js')
  assert.ok(ratings.includes('onechat.insights.ratings.report'))
  for (const field of ['customer', 'agent', 'score', 'survey_status', 'provider_status', 'resolution_reason'])
    assert.ok(ratings.includes(field), field)
  assert.ok(nav.includes('Customer ratings'))
  assert.ok(router.includes('CustomerRatings'))
})

test('issue timeline includes notes, calls and default-visible activity with scoped pagination', () => {
  const source = read('../src/pages/IssueWorkspace.vue')
  const note = read('../src/components/Inbox/NoteBubble.vue')
  assert.ok(source.includes('activityVisible = ref(true)'))
  assert.ok(source.includes("item.kind === 'note'"))
  assert.ok(source.includes("item.kind === 'call'"))
  assert.match(source, /cursor:\s*timelineCursor\.value/)
  assert.match(source, /call\(api\s*\+\s*'add_note',\s*\{\s*name,\s*text\s*\}\)/)
  assert.match(source, /privateNote\.value\s*\?\s*sendInternalNote\(\)\s*:\s*sendText\(\)/)
  assert.ok(note.includes('onechat.inbox.issue_workspace.edit_note'))
  assert.ok(note.includes('onechat.inbox.issue_workspace.remove_note'))
  assert.ok(source.includes("actionMode === 'split' && !item.kind"))
})
