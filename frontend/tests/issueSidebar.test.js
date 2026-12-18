import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import test from 'node:test'
const read = (path) => readFileSync(new URL(path, import.meta.url), 'utf8')
test('issue workspace retains all actions and exposes separate agent-only customer/history tabs', () => {
  const workspace = read('../src/pages/IssueWorkspace.vue')
  for (const action of ['labels','activity','notes','flows','invite','calls','related','new_conversation','split','resolve','snooze'])
    assert.ok(workspace.includes("'" + action + "'"), action)
  assert.ok(workspace.includes('<IssueCustomerContext'))
  assert.ok(workspace.includes('<IssueHistoryPanel'))
  assert.ok(workspace.includes('@select="select"'))
  assert.ok(workspace.includes('v-if="detail && showDetails && !reviewMode"'))
  assert.ok(workspace.includes('const props = defineProps({ compact: Boolean })'))
})
test('customer and historical panels use issue-scoped endpoints only, with stale response guards', () => {
  const customer = read('../src/components/Inbox/IssueCustomerContext.vue')
  const history = read('../src/components/Inbox/IssueHistoryPanel.vue')
  for (const source of [customer,history]) {
    assert.ok(source.includes('name:props.issue'))
    assert.ok(source.includes('onBeforeUnmount'))
    assert.ok(source.includes('generation'))
    assert.ok(!source.includes('onechat.integrations.'))
  }
  assert.ok(customer.includes("section:'tasks'"))
  assert.ok(history.includes('conversation_history'))
})
