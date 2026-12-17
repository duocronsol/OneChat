<template>
  <div class="flex h-full min-h-0 flex-col bg-surface-base">
    <div
      v-if="!session.user.issue_inbox_enabled"
      class="border-b border-outline-gray-1 bg-surface-amber-1 px-4 py-2 text-sm text-ink-gray-7"
    >
      {{
        __('Issue Inbox routing is currently disabled. A OneChat Admin can enable it in Settings → Administration → Inbox rules. Existing legacy conversations are not moved automatically.')
      }}
    </div>
    <div v-if="session.user.is_admin" class="flex items-center gap-2 border-b px-3 py-1.5">
      <Button :variant="reviewMode ? 'subtle' : 'ghost'" :label="reviewMode ? __('Return to inbox') : __('Migration review')" @click="toggleReview" />
      <Button v-if="reviewMode" :variant="unmatchedMode ? 'subtle' : 'ghost'" :label="unmatchedMode ? __('Staged candidates') : __('Unmatched messages')" @click="toggleUnmatched" />
      <span v-if="reviewMode" class="text-xs text-ink-gray-5">{{ __('Staged history is read-only until verified; no ownership is inferred.') }}</span>
    </div>
    <div v-if="reviewMode && unmatchedMode" class="min-h-0 flex-1 overflow-y-auto p-4">
      <h2 class="mb-2 text-sm font-semibold">{{ __('Unmatched historical or ambiguous messages') }}</h2>
      <p class="mb-3 text-xs text-ink-gray-5">{{ __('These remain restricted to supervisors. No issue or agent is inferred from the customer identity.') }}</p>
      <div v-for="item in unmatchedRows" :key="item.name" class="mb-1 grid grid-cols-2 gap-2 rounded-md bg-surface-gray-2 px-3 py-2 text-xs sm:grid-cols-4">
        <span>{{ item.name }}</span><span>{{ item.whatsapp_contact }}</span><span>{{ item.whatsapp_account }}</span><span>{{ item.creation }}</span>
      </div>
      <Button v-if="moreUnmatched" :label="__('Load more')" @click="loadUnmatched(true)" />
      <p v-if="!unmatchedRows.length" class="text-xs text-ink-gray-5">{{ __('No unmatched messages on this page.') }}</p>
    </div>
    <div v-else class="flex min-h-0 flex-1">
      <ConversationList
        v-if="!reviewMode && route.query.from === 'inbox' && (!compact || !selected)"
        :active-issue="selected"
        :compact="compact"
        class="min-w-0"
        :class="compact ? 'flex-1' : 'w-72 shrink-0 border-r 2xl:w-80'"
      />
      <IssueConversationList
        v-else-if="!compact || !selected"
        :rows="rows"
        :review="reviewMode"
        :selected="selected"
        :loading="loading"
        :has-more="hasMore"
        class="min-w-0"
        :class="compact ? 'flex-1' : 'w-80 shrink-0 border-r'"
        @select="select"
        @filter="filter"
        @search="searchIssues"
        @more="loadList(true)"
      />
      <section v-if="selected" class="flex min-w-0 flex-1 flex-col">
        <ConversationHeaderFrame :compact="compact">
          <template #navigation
            ><Button v-if="compact" variant="ghost" icon="lucide-arrow-left" :tooltip="__('Back')" @click="select(null)"
          /></template>
          <template #avatar><Avatar :label="detail?.contact_name || __('Conversation')" size="xl" /></template>
          <template #identity>
            <p class="truncate text-sm font-semibold">{{ detail?.subject || __('Conversation') }}</p>
            <p class="truncate text-xs text-ink-gray-5">
              {{ detail?.contact_name }}<span v-if="detail"> · {{ detail.name }}</span>
            </p>
          </template>
          <template #actions>
            <select
              v-if="!reviewMode && detail && detail.status !== 'Resolved' && agents.length"
              v-model="assignee"
              :disabled="assigning || threadLoading"
              class="max-w-40 rounded-lg border border-outline-gray-2 bg-surface-white px-2 py-1.5 text-xs text-ink-gray-8"
              :aria-label="__('Assigned agent')"
              @change="assignOwner"
            >
              <option value="">{{ __('Unassigned') }}</option>
              <option v-for="agent in agents" :key="agent.value" :value="agent.value">{{ agent.label }}</option>
            </select>
            <Badge v-if="detail" :label="detail.status" />
            <Badge v-if="detail?.issue_sla_due_at && detail.status !== 'Resolved'" :label="__('Reply due') + ' · ' + clock(detail.issue_sla_due_at)" />
            <Button v-if="detail && !reviewMode" variant="ghost" icon="lucide-settings-2" :tooltip="__('Conversation details')" @click="toggleDetails" />
            <Button variant="ghost" icon="lucide-refresh-cw" :tooltip="__('Refresh')" @click="refresh" />
          </template>
        </ConversationHeaderFrame>
        <div v-if="detail && showDetails && !reviewMode" class="space-y-3 border-b border-outline-gray-1 p-3 text-sm">
          <div v-if="detail.status !== 'Resolved'" class="flex flex-wrap items-end gap-2">
            <label class="min-w-40 flex-1 text-xs text-ink-gray-6">
              {{ __('Subject') }}
              <input v-model="subjectDraft" maxlength="140" class="mt-1 w-full rounded-md border border-outline-gray-2 bg-surface-white p-2 text-sm" />
            </label>
            <Button :label="__('Save subject')" :disabled="mutating || !subjectDraft.trim() || subjectDraft === detail.subject" @click="perform('subject', { value: subjectDraft })" />
            <Button v-if="detail.status === 'Open'" :label="__('Mark pending')" :disabled="mutating" @click="perform('status', { value: 'Pending' })" />
            <Button v-if="detail.status === 'Pending'" :label="__('Mark open')" :disabled="mutating" @click="perform('status', { value: 'Open' })" />
            <Button :label="__('Resolve')" :disabled="mutating" @click="panelMode = 'resolve'" />
          </div>
          <div v-if="detail.status !== 'Resolved'" class="flex flex-wrap items-end gap-2">
            <label class="min-w-32 flex-1 text-xs text-ink-gray-6">
              {{ __('Team') }}
              <select v-model="teamDraft" class="mt-1 w-full rounded-md border border-outline-gray-2 bg-surface-white p-2 text-sm" @change="changeTeam">
                <option value="">{{ __('No team') }}</option>
                <option v-for="team in teams" :key="team.value" :value="team.value">{{ team.label }}</option>
              </select>
            </label>
            <label class="min-w-32 flex-1 text-xs text-ink-gray-6">
              {{ __('Agent') }}
              <select v-model="ownerDraft" class="mt-1 w-full rounded-md border border-outline-gray-2 bg-surface-white p-2 text-sm">
                <option value="">{{ __('Unassigned') }}</option>
                <option v-for="agent in teamAgents" :key="agent.value" :value="agent.value">{{ agent.label }}</option>
              </select>
            </label>
            <Button :label="__('Change assignment')" :disabled="mutating || (!ownerDraft && !session.user.is_admin)" @click="perform('assign', {owner: ownerDraft || null, team: teamDraft})" />
          </div>
          <div class="flex flex-wrap gap-2">
            <Button variant="outline" icon="lucide-plus" :label="__('New conversation')" @click="panelMode = 'new_conversation'" />
            <Button v-if="detail.status !== 'Resolved'" variant="outline" icon="lucide-split" :label="__('Split messages')" @click="panelMode = 'split'" />
            <Button variant="outline" icon="lucide-link" :label="__('Related conversations')" @click="openRelated" />
            <Button variant="outline" icon="lucide-phone" :label="__('Call history')" @click="openCalls" />
            <Button variant="outline" icon="lucide-notebook" :label="__('Notes and follow-ups')" @click="openNotes" />
            <Button v-if="detail.assigned_to === currentUser && detail.status !== 'Resolved'" variant="outline" icon="lucide-phone-outgoing" :label="__('Request callback')" @click="panelMode = 'invite'; inviteDraft = __('Please call me when you are available.')" />
          </div>
          <div v-if="panelMode === 'resolve'" class="rounded-md bg-surface-gray-2 p-3">
            <p>{{ __('Resolve this conversation? New customer work can continue in a separate conversation.') }}</p>
            <Button class="mt-2" :label="__('Confirm resolution')" :disabled="mutating" @click="perform('status', {value: 'Resolved'})" />
            <Button class="ml-2" variant="ghost" :label="__('Cancel')" @click="panelMode = ''" />
          </div>
          <div v-if="panelMode === 'new_conversation' || panelMode === 'split'" class="space-y-2 rounded-md bg-surface-gray-2 p-3">
            <p class="text-xs text-ink-gray-6">{{ panelMode === 'split' ? __('Select messages in the thread to move to a separate conversation.') : __('Create a separate conversation for this customer without moving history.') }}</p>
            <input v-model="newSubject" maxlength="140" :placeholder="__('Conversation subject')" class="w-full rounded-md border border-outline-gray-2 bg-surface-white p-2" />
            <Button :label="panelMode === 'split' ? __('Move selected messages') + ' (' + chosen.length + ')' : __('Create conversation')" :disabled="mutating || !newSubject.trim() || (panelMode === 'split' && !chosen.length)" @click="createOrSplit" />
            <Button variant="ghost" :label="__('Cancel')" @click="panelMode = ''; chosen = []" />
          </div>
          <div v-if="panelMode === 'related'" class="max-h-48 space-y-1 overflow-auto">
            <p v-if="!relatedRows.length" class="text-xs text-ink-gray-5">{{ __('No other accessible conversations') }}</p>
            <div v-for="item in relatedRows" :key="item.name" class="flex items-center gap-2 rounded-md bg-surface-gray-2 px-2 py-1">
              <button type="button" class="min-w-0 flex-1 truncate text-left" @click="select(item.name)">{{ item.subject || item.name }} · {{ item.status }}</button>
              <Badge v-if="item.linked" :label="__('Related')" />
              <Button v-else :label="__('Link')" :disabled="mutating" size="sm" @click="linkRelated(item.name)" />
            </div>
          </div>
          <div v-if="panelMode === 'invite'" class="space-y-2 rounded-md bg-surface-gray-2 p-3">
            <p class="text-xs text-ink-gray-6">{{ __('Send a customer-initiated WhatsApp callback invitation to your assigned conversation. Calling features and an open reply window are required.') }}</p>
            <textarea v-model="inviteDraft" maxlength="1024" rows="2" class="w-full rounded-md border border-outline-gray-2 bg-surface-white p-2" />
            <Button :label="__('Send callback invitation')" :disabled="mutating || !inviteDraft.trim()" @click="sendInvite" />
            <Button variant="ghost" :label="__('Cancel')" @click="panelMode = ''" />
          </div>
          <div v-if="panelMode === 'calls'" class="max-h-48 space-y-1 overflow-auto">
            <p v-if="!callRows.length" class="text-xs text-ink-gray-5">{{ __('No correlated invitations for this conversation') }}</p>
            <div v-for="item in callRows" :key="item.name" class="flex items-center gap-2 rounded-md bg-surface-gray-2 px-2 py-1 text-xs">
              <span class="min-w-0 flex-1">{{ clock(item.creation) }} · {{ __(item.call?.status || item.status) }}</span>
              <span v-if="item.call?.started_at">{{ __('Call') }} · {{ clock(item.call.started_at) }}</span>
            </div>
          </div>
          <div v-if="panelMode === 'notes'" class="space-y-2 rounded-md bg-surface-gray-2 p-3 text-xs">
            <p class="font-medium">{{ __('Internal notes') }}</p>
            <div v-for="note in issueNotes" :key="note.name" class="rounded bg-surface-white p-2">
              <p class="whitespace-pre-wrap break-words">{{ note.content }}</p>
              <p class="mt-1 text-ink-gray-5">{{ note.owner }} · {{ clock(note.creation) }}</p>
            </div>
            <div v-if="detail.assigned_to === currentUser && detail.status !== 'Resolved'" class="space-y-2">
              <textarea v-model="noteDraft" maxlength="4096" rows="2" :placeholder="__('Add an internal note')" class="w-full rounded-md border p-2" />
              <Button :label="__('Save note')" :disabled="!noteDraft.trim() || mutating" @click="saveNote" />
              <p class="font-medium">{{ __('Personal follow-up') }}</p>
              <div class="flex flex-wrap items-center gap-2">
                <input v-model="followupAt" type="datetime-local" class="rounded-md border p-2" />
                <label class="flex items-center gap-1"><input v-model="followupUnanswered" type="checkbox" />{{ __('Only if customer has not replied') }}</label>
              </div>
              <input v-model="followupDraft" maxlength="4096" :placeholder="__('Follow-up note (optional)')" class="w-full rounded-md border p-2" />
              <Button :label="__('Set follow-up')" :disabled="!followupAt || mutating" @click="saveFollowup" />
            </div>
            <div v-for="reminder in issueReminders" :key="reminder.name" class="flex items-center gap-2 rounded bg-surface-white p-2">
              <span class="min-w-0 flex-1">{{ reminder.remind_at }} · {{ reminder.note || __('Follow-up') }}</span>
              <Button :label="__('Cancel')" variant="ghost" :disabled="mutating" @click="cancelFollowup(reminder.name)" />
            </div>
          </div>
          <p v-if="actionError" role="alert" class="text-xs text-ink-red-6">{{ actionError }}</p>
        </div>
        <div v-if="reviewMode && detail" class="space-y-2 border-b px-3 py-2 text-sm">
          <p class="text-xs text-ink-gray-6">{{ __('Historical candidate') }} · {{ reviewCount }} {{ __('messages') }}. {{ __('Review every message before granting ownership.') }}</p>
          <Button v-if="!approvalOpen && reviewSnapshot && messages.length === reviewCount" :label="__('Review ownership')" @click="openApproval" />
          <div v-if="approvalOpen" class="flex flex-wrap items-end gap-2">
            <label class="min-w-32 flex-1 text-xs">{{ __('Team') }}
              <select v-model="teamDraft" class="mt-1 w-full rounded-md border p-2" @change="changeTeam">
                <option value="">{{ __('No team') }}</option>
                <option v-for="team in teams" :key="team.value" :value="team.value">{{ team.label }}</option>
              </select>
            </label>
            <label class="min-w-32 flex-1 text-xs">{{ __('Confirmed owner') }}
              <select v-model="ownerDraft" class="mt-1 w-full rounded-md border p-2">
                <option value="">{{ __('Choose an agent') }}</option>
                <option v-for="agent in teamAgents" :key="agent.value" :value="agent.value">{{ agent.label }}</option>
              </select>
            </label>
            <label class="min-w-32 flex-1 text-xs">{{ __('Type APPROVE to grant access') }}
              <input v-model="reviewConfirm" class="mt-1 w-full rounded-md border p-2" />
            </label>
            <Button :label="__('Approve history')" :disabled="reviewConfirm !== 'APPROVE' || !ownerDraft || mutating || messages.length !== reviewCount" @click="approveReview" />
          </div>
          <p v-if="actionError" class="text-xs text-ink-red-6" role="alert">{{ actionError }}</p>
          <p v-if="!reviewSnapshot" class="text-xs text-ink-gray-5">{{ __('This candidate needs maintenance review; it cannot be approved here.') }}</p>
        </div>
        <div v-if="error" class="p-4 text-sm text-ink-red-6" role="alert">{{ error }}</div>
        <div v-else-if="threadLoading" class="p-5 text-sm text-ink-gray-5" role="status">{{ __('Loading conversation…') }}</div>
        <div v-else class="min-h-0 flex-1 overflow-y-auto p-4">
          <div class="mx-auto flex max-w-3xl flex-col gap-3">
            <Button
              v-if="moreMessages"
              class="self-center"
              variant="subtle"
              :loading="olderLoading"
              :label="__('Earlier messages')"
              @click="loadOlder"
            />
            <p v-if="!messages.length" class="py-8 text-center text-sm text-ink-gray-5">{{ __('No messages in this conversation') }}</p>
            <div
              v-for="item in messages"
              :key="item.name"
              class="max-w-[85%] rounded-xl px-3 py-2 text-sm"
              :class="item.type === 'Outgoing' ? 'self-end bg-surface-green-1' : 'self-start bg-surface-gray-2'"
            >
              <label v-if="showDetails && panelMode === 'split'" class="mb-1 flex items-center gap-2 text-xs">
                <input v-model="chosen" type="checkbox" :value="item.name" :disabled="chosen.length >= 100 && !chosen.includes(item.name)" />
                {{ __('Move this message') }}
              </label>
              <p class="whitespace-pre-wrap break-words">{{ item.message || __(item.content_type || 'Message') }}</p>
              <a v-if="item.attachment" :href="item.attachment.url" target="_blank" rel="noopener noreferrer" class="mt-1 block break-all text-xs underline">{{ item.attachment.name }}</a>
              <button v-if="!reviewMode && detail?.assigned_to === currentUser && detail?.status !== 'Resolved'" type="button" class="mt-1 text-xs text-ink-gray-6 hover:underline" @click="quoted = item">{{ __('Reply') }}</button>
              <p class="mt-1 text-right text-xs text-ink-gray-5">{{ clock(item.creation) }}</p>
            </div>
          </div>
        </div>
        <form v-if="!reviewMode && detail?.assigned_to === currentUser && detail?.status !== 'Resolved'" class="border-t p-3" @submit.prevent="sendText">
          <div v-if="quoted" class="mx-auto mb-2 flex max-w-3xl items-center gap-2 rounded-md bg-surface-gray-2 p-2 text-xs">
            <span class="flex-1 truncate">{{ __('Replying to') }}: {{ quoted.message || quoted.content_type }}</span>
            <Button variant="ghost" icon="lucide-x" :tooltip="__('Cancel reply')" @click="quoted = null" />
          </div>
          <div v-if="selectedFile || templateOpen" class="mx-auto mb-2 flex max-w-3xl flex-wrap items-center gap-2 text-xs">
            <span v-if="selectedFile" class="flex-1 truncate">{{ selectedFile.name }}</span>
            <Button v-if="selectedFile" variant="ghost" icon="lucide-x" :tooltip="__('Remove attachment')" @click="selectedFile = null" />
            <select v-if="templateOpen" v-model="selectedTemplate" class="min-w-32 flex-1 rounded-md border p-2">
              <option value="">{{ __('Choose approved text template') }}</option>
              <option v-for="item in templateOptions" :key="item.value" :value="item.value">{{ item.label }} · {{ item.language }}</option>
            </select>
            <Button v-if="templateOpen" :label="__('Send template')" :disabled="!selectedTemplate || sending" @click="sendTemplate" />
            <Button v-if="templateOpen" variant="ghost" icon="lucide-x" :tooltip="__('Close templates')" @click="templateOpen = false" />
          </div>
          <div class="mx-auto flex max-w-3xl items-end gap-2">
            <input ref="fileInput" type="file" class="hidden" @change="chooseFile" />
            <Button variant="ghost" icon="lucide-paperclip" :tooltip="__('Attach file')" :disabled="sending" @click="fileInput?.click()" />
            <Button variant="ghost" icon="lucide-file-text" :tooltip="__('Approved templates')" :disabled="sending" @click="openTemplates" />
            <textarea
              v-model="draft"
              rows="2"
              maxlength="4096"
              :disabled="sending || threadLoading"
              :placeholder="__('Write a reply…')"
              class="min-h-11 max-h-36 min-w-0 flex-1 resize-y rounded-lg border border-outline-gray-2 bg-surface-white px-3 py-2 text-sm text-ink-gray-9 outline-none focus:border-outline-gray-4"
              @keydown.ctrl.enter.prevent="sendText"
              @keydown.meta.enter.prevent="sendText"
            />
            <Button type="submit" icon="lucide-send" :label="__('Send')" :loading="sending" :disabled="(!draft.trim() && !selectedFile) || sending || threadLoading" />
          </div>
          <p class="mx-auto mt-1 max-w-3xl text-xs text-ink-gray-5">{{ __('Replies are sent only within this assigned conversation.') }}</p>
        </form>
        <div v-else class="border-t px-4 py-3 text-center text-xs text-ink-gray-5">{{ reviewMode ? __('Staged review is read-only.') : detail?.status === 'Resolved' ? __('This conversation is resolved.') : __('Only the assigned agent can reply.') }}</div>
      </section>
      <div v-else-if="!compact" class="flex flex-1 flex-col items-center justify-center gap-2 p-6 text-center">
        <EmptyStateIllustration name="conversation" :size="140" />
        <p class="text-base font-medium">{{ __('Pick a conversation') }}</p>
        <p class="max-w-xs text-sm text-ink-gray-5">{{ __('Each issue has its own history and assigned agent.') }}</p>
        <p v-if="error" class="text-sm text-ink-red-6" role="alert">{{ error }}</p>
      </div>
    </div>
  </div>
</template>
<script setup>
import { onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Badge, Button, FileUploadHandler, call } from 'frappe-ui'
import IssueConversationList from '@/components/Inbox/IssueConversationList.vue'
import ConversationList from '@/components/Inbox/ConversationList.vue'
import ConversationHeaderFrame from '@/components/Inbox/ConversationHeaderFrame.vue'
import EmptyStateIllustration from '@/components/Common/EmptyStateIllustration.vue'
import { clock } from '@/utils/format'
import { useSocket } from '@/data/socket'
import { translate as __ } from '@/translation'
import { session } from '@/data/session'
import { startInbox, setFilters, STATUSES } from '@/data/inbox'
defineProps({ compact: Boolean })
const route = useRoute(),
  router = useRouter(),
  socket = useSocket()
const currentUser = session.user.name || window.frappe?.session?.user || '',
  rows = ref([]),
  selected = ref(null),
  detail = ref(null),
  messages = ref([]),
  draft = ref(''),
  assignee = ref(''),
  agents = ref([])
const sending = ref(false),
  assigning = ref(false)
const loading = ref(false),
  threadLoading = ref(false),
  olderLoading = ref(false),
  hasMore = ref(false),
  moreMessages = ref(false),
  error = ref(''),
  status = ref('Open')
const api = 'onechat.inbox.issue_workspace.'
const showDetails = ref(false), subjectDraft = ref(''), newSubject = ref(''), panelMode = ref('')
const teams = ref([]), teamAgents = ref([]), teamDraft = ref(''), ownerDraft = ref('')
const relatedRows = ref([]), chosen = ref([]), quoted = ref(null), mutating = ref(false), actionError = ref('')
const unmatchedMode = ref(false), unmatchedRows = ref([]), moreUnmatched = ref(false)
const reviewMode = ref(false), reviewCount = ref(0), reviewSnapshot = ref(null), reviewConfirm = ref(''), approvalOpen = ref(false)
const inviteDraft = ref(''), callRows = ref([])
const issueNotes = ref([]), issueReminders = ref([]), noteDraft = ref(''), followupDraft = ref(''), followupAt = ref(''), followupUnanswered = ref(true)
async function openNotes() {
  panelMode.value = 'notes'
  const name = selected.value, generation = threadGeneration
  try {
    const result = await call(api + 'notes_and_followups', {name})
    if (disposed || name !== selected.value || generation !== threadGeneration || !showDetails.value) return
    issueNotes.value = result.notes || []
    issueReminders.value = result.reminders || []
  } catch { if (name === selected.value) actionError.value = __('Could not load conversation notes and follow-ups.') }
}
async function notesAction(method, values) {
  const name = selected.value
  if (mutating.value || !name) return
  mutating.value = true
  actionError.value = ''
  try {
    await call(api + method, {name, ...values})
    if (name !== selected.value || disposed) return
    noteDraft.value = ''; followupDraft.value = ''; followupAt.value = ''
    await openNotes()
  } catch (e) { if (name === selected.value) actionError.value = e?.messages?.[0] || __('Could not save the conversation action.') }
  finally { mutating.value = false }
}
function saveNote() { void notesAction('add_note', {text: noteDraft.value}) }
function saveFollowup() { void notesAction('add_followup', {remind_at: followupAt.value.replace('T', ' '), note: followupDraft.value, only_if_no_reply: followupUnanswered.value ? 1 : 0}) }
function cancelFollowup(reminder) { void notesAction('cancel_followup', {reminder}) }
const fileInput = ref(null), selectedFile = ref(null), templateOpen = ref(false), templateOptions = ref([]), selectedTemplate = ref('')
function chooseFile(event) {
  selectedFile.value = event.target.files?.[0] || null
  event.target.value = ''
}
async function openTemplates() {
  const name = selected.value, generation = threadGeneration
  templateOpen.value = !templateOpen.value
  selectedTemplate.value = ''
  if (!templateOpen.value) return
  try {
    const rows = await call(api + 'template_options', {name})
    if (name === selected.value && generation === threadGeneration && !disposed) templateOptions.value = rows || []
  } catch { if (name === selected.value) error.value = __('Could not load approved templates.') }
}
async function sendTemplate() {
  const name = selected.value
  if (!name || !selectedTemplate.value || sending.value) return
  sending.value = true
  try {
    await call(api + 'send_template', {name, template: selectedTemplate.value})
    if (name !== selected.value || disposed) return
    templateOpen.value = false
    selectedTemplate.value = ''
    await loadThread(name)
    void loadList()
  } catch { if (name === selected.value) error.value = __('Template could not be sent.') }
  finally { sending.value = false }
}
const search = ref('')
function toggleUnmatched() {
  unmatchedMode.value = !unmatchedMode.value
  select(null)
  if (unmatchedMode.value) void loadUnmatched()
  else { unmatchedRows.value = []; void loadList() }
}
async function loadUnmatched(append = false) {
  try {
    const data = await call(api + 'review_unmatched', {start: append ? unmatchedRows.value.length : 0, limit: 30})
    if (!reviewMode.value || !unmatchedMode.value || disposed) return
    const fresh = data.rows || []
    unmatchedRows.value = append ? [...unmatchedRows.value, ...fresh] : fresh
    moreUnmatched.value = fresh.length === 30
  } catch { if (!disposed) unmatchedRows.value = [] }
}
function toggleReview() {
  unmatchedMode.value = false
  unmatchedRows.value = []
  reviewMode.value = !reviewMode.value
  select(null)
  revokeAndRefresh()
}
let searchTimer
let teamRequest = 0
function searchIssues(value) {
  search.value = value
  clearTimeout(searchTimer)
  searchTimer = setTimeout(() => { rows.value = []; void loadList() }, 250)
}
async function openApproval() {
  const name = selected.value, generation = threadGeneration
  approvalOpen.value = true
  reviewConfirm.value = ''
  teamDraft.value = ''
  ownerDraft.value = ''
  try {
    const data = await call(api + 'teams', {name})
    if (name !== selected.value || generation !== threadGeneration || disposed) return
    teams.value = data || []
    await loadTeamAgents()
  } catch { actionError.value = __('Could not load ownership choices.') }
}
async function approveReview() {
  const name = selected.value
  if (mutating.value || !reviewSnapshot.value || messages.value.length !== reviewCount.value) return
  mutating.value = true
  actionError.value = ''
  try {
    const result = await call(api + 'review_approve', { name, owner: ownerDraft.value, team: teamDraft.value,
      confirmed_count: reviewCount.value, snapshot: reviewSnapshot.value, confirm: reviewConfirm.value })
    if (disposed || name !== selected.value) return
    approvalOpen.value = false
    reviewMode.value = false
    await loadThread(result.conversation.name)
    void loadList()
  } catch (e) { if (name === selected.value) actionError.value = e?.messages?.[0] || __('Historical approval failed. Check shared files and staged history.') }
  finally { mutating.value = false }
}
async function toggleDetails() {
  showDetails.value = !showDetails.value
  if (!showDetails.value || !detail.value) return
  const name = selected.value, generation = threadGeneration
  subjectDraft.value = detail.value.subject || ''
  teamDraft.value = detail.value.team || ''
  ownerDraft.value = detail.value.assigned_to || ''
  actionError.value = ''
  try {
    const data = await call(api + 'teams', { name })
    if (name !== selected.value || disposed || generation !== threadGeneration || !showDetails.value) return
    teams.value = data || []
    await loadTeamAgents()
  } catch {
    if (name === selected.value) actionError.value = __('Could not load assignment choices.')
  }
}
async function loadTeamAgents() {
  const name = selected.value, request = ++teamRequest, generation = threadGeneration
  const data = await call(api + 'agents', { name, team: teamDraft.value })
  if (request !== teamRequest || name !== selected.value || disposed || generation !== threadGeneration || (!showDetails.value && !approvalOpen.value)) return
  teamAgents.value = data || []
}
async function changeTeam() {
  ownerDraft.value = ''
  try { await loadTeamAgents() } catch { actionError.value = __('Could not load team agents.') }
}
async function perform(method, values) {
  const name = selected.value
  if (!name || mutating.value || !detail.value) return
  mutating.value = true
  actionError.value = ''
  try {
    const data = await call(api + method, {name, ...values})
    if (disposed || name !== selected.value) return
    panelMode.value = ''
    chosen.value = []
    newSubject.value = ''
    if (data.transferred) { select(null); rows.value = []; void loadList(); return }
    if (data.conversation?.name !== name) select(data.conversation?.name || null)
    else await loadThread(name)
    void loadList()
  } catch (e) {
    if (name === selected.value && !disposed) actionError.value = e?.messages?.[0] || __('Conversation action failed. Check access and message selection.')
  } finally { mutating.value = false }
}
function createOrSplit() {
  const data = {subject: newSubject.value.trim()}
  if (panelMode.value === 'split') data.messages = chosen.value
  void perform(panelMode.value, data)
}
async function openCalls() {
  panelMode.value = 'calls'
  callRows.value = []
  const name = selected.value, generation = threadGeneration
  try {
    const result = await call(api + 'call_history', { name })
    if (name === selected.value && generation === threadGeneration && !disposed) callRows.value = result.rows || []
  } catch { if (name === selected.value) actionError.value = __('Could not load call history.') }
}
async function sendInvite() {
  const name = selected.value
  if (!name || mutating.value || !inviteDraft.value.trim()) return
  mutating.value = true
  actionError.value = ''
  try {
    const data = await call(api + 'invite_call', {name, message: inviteDraft.value.trim()})
    if (name !== selected.value || disposed) return
    if (data.status !== 'sent') {
      actionError.value = __('WhatsApp did not confirm the callback invitation. Check the conversation before retrying.')
      return
    }
    inviteDraft.value = ''
    await loadThread(name)
    await openCalls()
    void loadList()
  } catch { if (name === selected.value) actionError.value = __('Callback invitation failed. Verify calling access and the WhatsApp reply window.') }
  finally { mutating.value = false }
}
async function openRelated() {
  panelMode.value = 'related'
  relatedRows.value = []
  const name = selected.value
  try {
    const result = await call(api + 'related', { name })
    if (name === selected.value && !disposed) relatedRows.value = result.rows || []
  } catch { if (name === selected.value) actionError.value = __('Could not load related conversations.') }
}
async function linkRelated(target) {
  const name = selected.value
  if (mutating.value || !name) return
  mutating.value = true
  actionError.value = ''
  try {
    const result = await call(api + 'link', {name, target})
    if (name === selected.value && !disposed) relatedRows.value = result.rows || []
  } catch { if (name === selected.value) actionError.value = __('Could not link the conversation.') }
  finally { mutating.value = false }
}
let listGeneration = 0,
  threadGeneration = 0,
  disposed = false
async function loadList(append = false) {
  if (disposed || (append && loading.value)) return
  const generation = ++listGeneration
  loading.value = true
  try {
    const result = await call(api + (reviewMode.value ? 'review_list' : 'list_issues'), { ...(reviewMode.value ? {} : {status: status.value, search: search.value}), start: append ? rows.value.length : 0, limit: 30 })
    if (disposed || generation !== listGeneration) return
    const fresh = result.rows || []
    rows.value = append ? [...new Map([...rows.value, ...fresh].map((row) => [row.name, row])).values()] : fresh
    hasMore.value = fresh.length === 30
  } catch {
    if (generation === listGeneration && !disposed) {
      rows.value = []
      hasMore.value = false
      error.value = __('Unable to load conversations.')
    }
  } finally {
    if (generation === listGeneration && !disposed) loading.value = false
  }
}
async function loadThread(name) {
  const generation = ++threadGeneration
  detail.value = null
  messages.value = []
  moreMessages.value = false
  olderLoading.value = false
  error.value = ''
  if (!name) {
    threadLoading.value = false
    return
  }
  threadLoading.value = true
  try {
    const result = await call(api + (reviewMode.value ? 'review_thread' : 'thread'), { name, limit: 40 })
    if (disposed || generation !== threadGeneration || name !== selected.value) return
    detail.value = result.conversation
    if (reviewMode.value) { reviewCount.value = result.staged_count; reviewSnapshot.value = result.snapshot }
    assignee.value = detail.value.assigned_to || ''
    messages.value = [...(result.messages || [])].reverse()
    moreMessages.value = messages.value.length === 40
    subjectDraft.value = detail.value.subject || ''
    if (!reviewMode.value && detail.value.assigned_to === currentUser && detail.value.issue_unread_count && messages.value.length) {
      void call(api + 'mark_read', {name, latest: messages.value.at(-1).name}).then(ok => { if (ok && name === selected.value && !disposed) void loadList() }).catch(() => {})
    }
    if (!reviewMode.value) void loadAgents(name)
  } catch {
    if (generation === threadGeneration && !disposed) {
      error.value = __('This conversation is unavailable or no longer assigned to you.')
      detail.value = null
      messages.value = []
    }
  } finally {
    if (generation === threadGeneration && !disposed) threadLoading.value = false
  }
}
async function loadAgents(name) {
  try {
    const result = await call(api + 'agents', { name })
    if (!disposed && name === selected.value) agents.value = result || []
  } catch {
    if (!disposed && name === selected.value) agents.value = []
  }
}
async function assignOwner() {
  const name = selected.value
  if (!name || assigning.value || !detail.value) return
  assigning.value = true
  error.value = ''
  try {
    const result = await call(api + 'assign', { name, owner: assignee.value || null })
    if (disposed || name !== selected.value) return
    if (result.transferred) { select(null); rows.value = []; void loadList(); return }
    detail.value = result.conversation
    assignee.value = detail.value.assigned_to || ''
    void loadList()
  } catch {
    if (!disposed && name === selected.value) {
      assignee.value = detail.value?.assigned_to || ''
      error.value = __('Assignment could not be changed. Check team and account access.')
    }
  } finally {
    assigning.value = false
  }
}
async function sendText() {
  const text = draft.value.trim()
  const name = selected.value
  if ((!text && !selectedFile.value) || !name || sending.value || detail.value?.assigned_to !== currentUser) return
  sending.value = true
  error.value = ''
  try {
    let attach = null, content_type = 'text'
    const file = selectedFile.value, generation = threadGeneration
    if (file) {
      const uploader = new FileUploadHandler()
      const uploaded = await uploader.upload(file, {upload_endpoint: '/api/method/onechat.whatsapp.message.upload_whatsapp_attachment', private: true, doctype: 'OneChat Conversation', docname: name})
      if (disposed || name !== selected.value || generation !== threadGeneration) return
      attach = uploaded.file_url
      if (!attach) throw new Error('Upload not confirmed')
      const type = (file.type || '').split('/')[0]
      content_type = ['image', 'video', 'audio'].includes(type) ? type : 'document'
    }
    await call(api + 'send', { name, message: text, content_type, attach, reply_to: quoted.value?.name || null })
    if (disposed || name !== selected.value) return
    draft.value = ''
    selectedFile.value = null
    quoted.value = null
    await loadThread(name)
    void loadList()
  } catch {
    if (!disposed && name === selected.value) error.value = __('Message could not be sent. Check the WhatsApp window and conversation assignment.')
  } finally {
    sending.value = false
  }
}
async function loadOlder() {
  if (olderLoading.value || !messages.value.length || !moreMessages.value) return
  const generation = threadGeneration,
    name = selected.value
  olderLoading.value = true
  try {
    const result = await call(api + (reviewMode.value ? 'review_thread' : 'thread'), { name, limit: 40, before: messages.value[0].creation })
    if (disposed || generation !== threadGeneration || name !== selected.value) return
    if (reviewMode.value && result.snapshot !== reviewSnapshot.value) {
      await loadThread(name)
      return
    }
    const older = [...(result.messages || [])].reverse()
    messages.value = [...new Map([...older, ...messages.value].map((row) => [row.name, row])).values()]
    moreMessages.value = older.length === 40
  } catch {
    if (generation === threadGeneration && !disposed) {
      detail.value = null
      messages.value = []
      moreMessages.value = false
      error.value = __('Conversation access could not be verified.')
    }
  } finally {
    if (generation === threadGeneration && !disposed) olderLoading.value = false
  }
}
function select(name) {
  router.replace({ name: 'IssueWorkspace', params: { issue: name || '' }, query: route.query })
}
function filter(value) {
  status.value = value
  rows.value = []
  select(null)
  void loadList()
}
function revokeAndRefresh() {
  teamRequest++
  showDetails.value = false
  approvalOpen.value = false
  reviewConfirm.value = ''
  panelMode.value = ''
  chosen.value = []
  quoted.value = null
  selectedFile.value = null
  selectedTemplate.value = ''
  templateOpen.value = false
  templateOptions.value = []
  draft.value = ''
  agents.value = []
  teams.value = []
  teamAgents.value = []
  relatedRows.value = []
  unmatchedRows.value = []
  if (reviewMode.value && unmatchedMode.value) void loadUnmatched()
  callRows.value = []
  issueNotes.value = []; issueReminders.value = []; noteDraft.value = ''; followupDraft.value = ''; followupAt.value = ''
  inviteDraft.value = ''
  actionError.value = ''
  refresh()
}
function refresh() {
  // Revoke rendered history immediately; late responses from an earlier
  // selection or assignment must not repopulate it.
  rows.value = []
  void loadList()
  void loadThread(selected.value)
}
watch(
  () => route.params.issue,
  (name) => {
    selected.value = name || null
    showDetails.value = false
    approvalOpen.value = false
    reviewConfirm.value = ''
    panelMode.value = ''
    chosen.value = []
    quoted.value = null
    selectedFile.value = null
    selectedTemplate.value = ''
    templateOpen.value = false
    templateOptions.value = []
    draft.value = ''
    agents.value = []
    teams.value = []
    teamAgents.value = []
    relatedRows.value = []
    callRows.value = []
    issueNotes.value = []; issueReminders.value = []; noteDraft.value = ''; followupDraft.value = ''; followupAt.value = ''
    inviteDraft.value = ''
    actionError.value = ''
    void loadThread(selected.value)
  },
  { immediate: true },
)
onMounted(() => {
  if (route.query.from === 'inbox') {
    startInbox()
    setFilters({view: ['unread','mine','mentions','overdue','followups','snoozed'].includes(route.query.view)?route.query.view:'all',link:route.query.link||null,status:route.query.status in STATUSES?route.query.status:null,label:route.query.label||null})
  }
  void loadList()
  socket.on('onechat_access_changed', revokeAndRefresh)
  socket.on('onechat_issue_message', refresh)
  socket.on('connect', revokeAndRefresh)
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(searchTimer)
  teamRequest++
  listGeneration++
  threadGeneration++
  socket.off('onechat_access_changed', revokeAndRefresh)
  socket.off('onechat_issue_message', refresh)
  socket.off('connect', revokeAndRefresh)
  rows.value = []
  messages.value = []
  detail.value = null
  draft.value = ''
  agents.value = []
})
</script>
