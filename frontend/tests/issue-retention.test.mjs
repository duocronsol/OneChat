import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
const read = (path) => readFileSync(new URL('../src/' + path, import.meta.url), 'utf8')

test('both issue lists expose the archive and shared list queries server pages', () => {
  const shared = read('components/Inbox/ConversationList.vue')
  const issue = read('components/Inbox/IssueConversationList.vue')
  assert.match(shared, /archiveMode\.value\s*\?\s*'Archived'/)
  assert.match(shared, /archiveMode\.value\s*\?\s*25\s*:\s*30/)
  assert.match(issue, /value: 'Archived'/)
  assert.match(shared, /onechat\.inbox\.issue_retention\.set_archive/)
})

test('retention settings and issue actions are permission gated', () => {
  assert.match(read('components/Settings/RetentionPanel.vue'), /IssueRetentionPanel v-if="session\.user\.is_onechat_admin"/)
  assert.match(read('pages/IssueWorkspace.vue'), /detail\.value\?\.can_archive/)
  assert.match(read('components/Inbox/ResolveDialog.vue'), /rules\.can_archive/)
  assert.match(read('components/Settings/IssueRetentionPanel.vue'), /issue_auto_purge:\s*false/)
})
