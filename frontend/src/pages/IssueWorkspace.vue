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
        v-if="!reviewMode && route.query.from === 'inbox' && (compact ? !selected : listOpen || !selected)"
        :active-issue="selected"
        :issue-revision="issueRevision"
        :compact="compact"
        class="min-w-0"
        :class="compact ? 'flex-1' : 'w-72 shrink-0 border-r 2xl:w-80'"
      />
      <IssueConversationList
        v-else-if="(reviewMode || route.query.from !== 'inbox') && (!compact || !selected)"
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
          <template #navigation><Button v-if="!compact" variant="ghost" :icon="listOpen ? 'lucide-panel-left-close' : 'lucide-panel-left-open'" :tooltip="listOpen ? __('Hide conversation list') : __('Show conversation list')" @click="listOpen = !listOpen" /><Button v-if="compact" variant="ghost" icon="lucide-arrow-left" :tooltip="__('Back')" @click="select(null)"
          /></template>
          <template #avatar><Avatar :label="detail?.contact_name || __('Conversation')" size="lg" class="shrink-0" /></template>
          <template #identity>
            <p class="truncate text-sm font-semibold">{{ detail?.subject || __('Conversation') }} <Badge v-for="label in detail?.labels || []" :key="label" :label="label" size="sm" /></p>
            <p class="truncate text-xs text-ink-gray-5">
              {{ detail?.contact_name }}<span v-if="detail?.mobile_no"> · {{ detail.mobile_no }}</span><span v-if="detail?.voice_reference"> · {{ __('Reference') }} {{ detail.voice_reference }}</span><span v-else-if="detail"> · {{ detail.name }}</span>
            </p>
          </template>
          <template #actions>
            <ConversationSearchButton v-if="detail && !reviewMode" :active="searching" :compact="compact" @toggle="searching = !searching" />
            <Button v-if="!compact && canReply && !reviewMode" variant="ghost" size="sm" icon="lucide-tag" :label="__('Labels')" :tooltip="__('Labels')" @click="openPanel('labels')" />
            <ConversationActions v-if="detail && !reviewMode" :key="selected" :issue="selected" @completed="refreshAfterAction" />
            <Button v-if="!compact && canReply && !reviewMode" variant="ghost" size="sm" icon="lucide-phone-outgoing" :label="__('Request callback')" :tooltip="__('Request WhatsApp callback')" @click="openPanel('invite')" />
            <Dropdown v-if="detail && !reviewMode" :options="headerActions" align="end">
              <Button variant="ghost" :size="compact ? 'lg' : 'sm'" icon="lucide-ellipsis-vertical" :label="__('More actions')" :tooltip="__('More actions')" />
            </Dropdown>
            <select
              v-if="!compact && !reviewMode && detail && detail.status !== 'Resolved' && agents.length"
              v-model="assignee"
              :disabled="assigning || threadLoading"
              class="max-w-40 rounded-lg border border-outline-gray-2 bg-surface-white px-2 py-1.5 text-xs text-ink-gray-8"
              :aria-label="__('Assigned agent')"
              @change="assignOwner"
            >
              <option value="">{{ __('Unassigned') }}</option>
              <option v-for="agent in agents" :key="agent.value" :value="agent.value">{{ agent.label }}</option>
            </select>
            <Dropdown v-if="detail && !reviewMode && detail.status !== 'Resolved'" :options="statusMenu" align="end">
              <Button variant="subtle" :theme="detail.status === 'Pending' ? 'orange' : 'green'" :icon-left="detail.status === 'Pending' ? 'lucide-clock' : 'lucide-circle'" :label="__(detail.status)" icon-right="lucide-chevron-down" :tooltip="__('Change status')" :loading="mutating" />
            </Dropdown>
            <Badge v-else-if="detail" :label="detail.status" />
            <Badge v-if="detail?.issue_sla_due_at && detail.status !== 'Resolved'" :label="__('Reply due') + ' · ' + clock(detail.issue_sla_due_at)" />
            <Button v-if="detail && !reviewMode" variant="ghost" :icon="showDetails ? 'lucide-panel-right-close' : 'lucide-panel-right-open'" :label="__('Conversation details')" :tooltip="__('Conversation details')" :aria-pressed="showDetails" :class="{'bg-surface-gray-3':showDetails}" @click="toggleDetails" />
            <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh')" :tooltip="__('Refresh')" @click="refresh" />
          </template>
        </ConversationHeaderFrame>
        <div v-if="detail && !reviewMode && detail.issue_unread_count && detail.assigned_to !== currentUser && !keepUnread" class="flex flex-wrap items-center gap-2 border-b bg-surface-amber-1 px-3 py-2 text-sm">
          <span class="flex-1">{{ __('This conversation is assigned to another agent. Keep it unread for them?') }}</span>
          <Button :label="__('Keep unread')" @click="keepUnread = true" />
          <Button :label="__('Mark read')" :loading="reading" @click="acknowledge(true)" />
        </div>
        <div v-if="searching && detail && !reviewMode" class="border-b px-3 py-2">
          <form class="flex items-center gap-2" @submit.prevent="searchThread">
            <input v-model="threadQuery" maxlength="100" class="min-w-0 flex-1 rounded-md border px-2 py-1 text-sm" :placeholder="__('Search in this conversation')" />
            <Button type="submit" icon="lucide-search" :label="__('Search')" :loading="searchBusy" :disabled="!threadQuery.trim()" />
            <Button variant="ghost" icon="lucide-x" :tooltip="__('Close search')" @click="searching = false; searchResults = []" />
          </form>
          <div v-if="searchResults.length" class="mt-2 max-h-48 space-y-1 overflow-auto">
            <div v-for="item in searchResults" :key="item.name" class="rounded bg-surface-gray-2 p-2 text-xs"><span class="text-ink-gray-5">{{ clock(item.creation) }}</span><p class="whitespace-pre-wrap break-words">{{ item.message }}</p></div>
          </div>
          <p v-else-if="searchDone" class="mt-1 text-xs text-ink-gray-5">{{ __('No matching messages') }}</p>
        </div>
        <div class="flex min-h-0 flex-1" :class="compact ? 'flex-col' : 'flex-row'">
        <aside v-if="detail && showDetails && !reviewMode" :aria-label="__('Conversation details')" class="flex min-h-0 flex-col border-outline-gray-1 bg-surface-base text-sm" :class="compact ? 'max-h-[55%] border-b' : 'order-last w-80 shrink-0 border-l 2xl:w-96'">
          <div class="flex shrink-0 items-center justify-between px-3 py-2">
            <h2 class="font-semibold">{{ __('Conversation details') }}</h2>
            <Button variant="ghost" icon="lucide-x" :label="__('Close details')" :tooltip="__('Close details')" @click="showDetails = false" />
          </div>
          <nav class="flex shrink-0 gap-1 border-b px-2" :aria-label="__('Conversation details sections')">
            <button v-for="tab in sidebarTabs" :key="tab.value" type="button" class="flex min-w-0 flex-1 items-center justify-center gap-1.5 border-b-2 px-1 py-2 text-xs font-medium focus-visible:focus-ring" :class="activeTab === tab.value ? 'border-ink-gray-9 text-ink-gray-9' : 'border-transparent text-ink-gray-5 hover:text-ink-gray-9'" :aria-current="activeTab === tab.value ? 'page' : undefined" @click="openPanel(tab.value)">
              <span :class="tab.icon" class="size-3.5 shrink-0" aria-hidden="true" />{{ tab.label }}
            </button>
          </nav>
          <div class="min-h-0 flex-1 space-y-3 overflow-y-auto p-3">
          <IssueCustomerContext v-if="panelMode === 'context'" :key="selected" :issue="selected" :detail="detail" :revision="contextRevision" @history="openPanel('history')" />
          <IssueHistoryPanel v-else-if="panelMode === 'history'" :key="selected" :issue="selected" :revision="contextRevision" @select="select" />
          <template v-else>
          <Button v-if="panelMode" variant="ghost" icon="lucide-arrow-left" :label="__('Back to details')" @click="openPanel('')" />
          <div v-if="panelMode === '' && detail.status !== 'Resolved' && canManage" class="flex flex-wrap items-end gap-2">
            <label class="min-w-40 flex-1 text-xs text-ink-gray-6">
              {{ __('Subject') }}
              <input v-model="subjectDraft" maxlength="140" class="mt-1 w-full rounded-md border border-outline-gray-2 bg-surface-white p-2 text-sm" />
            </label>
            <Button :label="__('Save subject')" :disabled="mutating || !subjectDraft.trim() || subjectDraft === detail.subject" @click="perform('subject', { value: subjectDraft })" />
            <Button v-if="detail.status === 'Open'" :label="__('Mark pending')" :disabled="mutating" @click="perform('status', { value: 'Pending' })" />
            <Button v-if="detail.status === 'Pending'" :label="__('Mark open')" :disabled="mutating" @click="perform('status', { value: 'Open' })" />
            <Button :label="__('Resolve')" :disabled="mutating" @click="panelMode = 'resolve'" />
          </div>
          <div v-if="panelMode === '' && detail.status !== 'Resolved' && canManage" class="flex flex-wrap items-end gap-2">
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
          <div v-if="panelMode === ''" class="flex flex-col items-stretch gap-1 border-t pt-2">
            <Button v-if="canReply" variant="outline" icon="lucide-alarm-clock" :label="detail.issue_snoozed_until ? __('Unsnooze') : __('Snooze')" @click="detail.issue_snoozed_until ? perform('snooze', {until: ''}): panelMode = 'snooze'" />
            <Button variant="subtle" icon="lucide-plus" :label="__('New conversation')" @click="openPanel('new_conversation')" />
            <Button v-if="detail.status !== 'Resolved'" variant="outline" icon="lucide-split" :label="__('Split messages')" @click="openPanel('split')" />
            <Button variant="subtle" icon="lucide-link" :label="__('Related conversations')" @click="openPanel('related')" />
            <Button variant="subtle" icon="lucide-phone" :label="__('Call history')" @click="openCalls" />
            <Button v-if="detail.assigned_to === currentUser && detail.status !== 'Resolved'" variant="outline" icon="lucide-git-fork" :label="__('Start / stop flow')" @click="openFlows" />
            <Button variant="subtle" icon="lucide-notebook" :label="__('Notes and follow-ups')" @click="openNotes" />
            <Button v-if="detail.assigned_to === currentUser && detail.status !== 'Resolved'" variant="outline" icon="lucide-phone-outgoing" :label="__('Request callback')" @click="panelMode = 'invite'; inviteDraft = __('Please call me when you are available.')" />
          </div>
          <div v-if="panelMode === 'labels'" class="flex flex-wrap items-center gap-2">
            <label v-for="item in labels.data || []" :key="item.name" class="flex items-center gap-1 rounded bg-surface-gray-2 p-2 text-xs">
              <input v-model="labelDraft" type="checkbox" :value="item.name" />{{ item.label_name }}
            </label>
            <Button :label="__('Save labels')" :disabled="mutating" @click="perform('set_labels', {labels: labelDraft})" />
          </div>
          <div v-if="panelMode === 'activity'" class="max-h-48 space-y-1 overflow-auto text-xs">
            <p v-if="!activityRows.length">{{ __('No recorded actions in this conversation') }}</p>
            <div v-for="(item, i) in activityRows" :key="i" class="rounded bg-surface-gray-2 p-2">{{ clock(item.creation) }} · {{ item.actor }} · {{ __(item.action_key) }} · {{ item.result_reference }}</div>
          </div>
          <div v-if="panelMode === 'snooze'" class="flex items-center gap-2">
            <input v-model="snoozeAt" type="datetime-local" class="rounded border p-2" />
            <Button :label="__('Snooze until')" :disabled="!snoozeAt || mutating" @click="perform('snooze', {until: snoozeAt.replace('T', ' ')})" />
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
          <div v-if="panelMode === 'flows'" class="space-y-2 rounded-md bg-surface-gray-2 p-3">
            <p v-if="flowActive" class="text-sm">{{ __('Active flow') }}: {{ flowActive.flow }} · {{ __(flowActive.status) }}</p>
            <Button v-if="flowActive" :label="__('Stop flow')" :disabled="mutating" @click="flowAction('stop_flow')" />
            <template v-else>
              <select v-model="flowSelected" class="w-full rounded-md border border-outline-gray-2 bg-surface-white p-2 text-sm" :aria-label="__('Published chat flow')">
                <option value="">{{ __('Select a published flow') }}</option>
                <option v-for="item in flowOptions" :key="item.name" :value="item.name">{{ item.flow_name }} · v{{ item.version }}</option>
              </select>
              <Button :label="__('Start flow')" :disabled="mutating || !flowSelected" @click="flowAction('start_flow')" />
              <p v-if="!flowOptions.length" class="text-xs text-ink-gray-5">{{ __('No compatible flow or open WhatsApp message window.') }}</p>
            </template>
          </div>
          <div v-if="panelMode === 'calls'" class="max-h-48 space-y-1 overflow-auto">
            <p v-if="!callRows.length" class="text-xs text-ink-gray-5">{{ __('No calls or callback invitations for this conversation') }}</p>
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
          </template>
          </div>
        </aside>
        <div class="flex min-h-0 min-w-0 flex-1 flex-col">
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
        <div v-else ref="timeline" class="min-h-0 flex-1 overflow-y-auto p-4">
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
            <div v-for="(item, index) in messages" v-show="reviewMode || item.content_type !== 'reaction'" :key="item.name">
              <DaySeparator v-if="index === 0 || String(messages[index-1].creation).slice(0,10) !== String(item.creation).slice(0,10)" :label="String(item.creation).slice(0,10)" />
              <label v-if="showDetails && panelMode === 'split'" class="mb-1 flex items-center gap-2 text-xs">
                <input v-model="chosen" type="checkbox" :value="item.name" :disabled="chosen.length >= 100 && !chosen.includes(item.name)" />
                {{ __('Move this message') }}
              </label>
              <MessageBubble :contact-name="detail?.contact_name || ''" :message="{...item, attach: item.attachment?.url, status: normalizeStatus(item.status)}" :first="index === 0 || messages[index-1].type !== item.type" :read-only="!canReply || reviewMode" :allow-reactions="item.content_type !== 'reaction'" @react="reactTo(item, $event)" @reply="quoted = item" @open="mediaUrl = $event" />
            </div>
          </div>
        </div>
        <div v-if="mediaUrl" class="fixed inset-0 z-50 flex items-center justify-center bg-black/70 p-8" @click.self="mediaUrl = ''">
          <img :src="mediaUrl" class="max-h-full max-w-full object-contain" alt="" />
          <Button class="absolute right-4 top-4" icon="lucide-x" :label="__('Close')" @click="mediaUrl = ''" />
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
          <ConversationComposerFrame class="mx-auto max-w-3xl">
            <textarea
              v-model="draft" rows="2" maxlength="4096" :disabled="sending || threadLoading"
              :placeholder="__('Write a reply…')"
              class="min-h-11 max-h-36 w-full resize-y bg-transparent px-3 py-2 text-sm outline-none"
              @keydown.ctrl.enter.prevent="sendText" @keydown.meta.enter.prevent="sendText"
            />
            <template #tools>
            <input ref="fileInput" type="file" class="hidden" @change="chooseFile" />
            <Button variant="ghost" icon="lucide-paperclip" :tooltip="__('Attach file')" :disabled="sending" @click="fileInput?.click()" />
            <Button variant="ghost" icon="lucide-file-text" :tooltip="__('Approved templates')" :disabled="sending" @click="openTemplates" />
            <Button variant="ghost" icon="lucide-zap" :tooltip="__('Quick replies')" @click="quickOpen = !quickOpen; if (!quickReplies.data?.length) quickReplies.fetch()" />
            <Button variant="ghost" icon="lucide-notebook-pen" :tooltip="__('Internal note')" @click="openPanel('notes')" />
            </template>
            <template #actions>
            <Button type="submit" icon="lucide-send" :label="__('Send')" :loading="sending" :disabled="(!draft.trim() && !selectedFile) || sending || threadLoading" />
            </template>
          </ConversationComposerFrame>
          <div v-if="quickOpen" class="mx-auto mt-2 max-h-36 max-w-3xl overflow-auto rounded-md border p-1">
            <Button v-for="item in quickReplies.data || []" :key="item.name" variant="ghost" :label="item.title || item.name" @click="chooseQuick(item)" />
            <p v-if="!quickReplies.data?.length" class="p-2 text-xs">{{ __('No quick replies configured.') }}</p>
          </div>
          <p class="mx-auto mt-1 max-w-3xl text-xs text-ink-gray-5">{{ __('Replies are sent only within this assigned conversation.') }}</p>
        </form>
        <div v-else class="border-t px-4 py-3 text-center text-xs text-ink-gray-5">{{ reviewMode ? __('Staged review is read-only.') : detail?.status === 'Resolved' ? __('This conversation is resolved.') : __('Only the assigned agent can reply.') }}</div>
        </div>
        </div>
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
import { computed, nextTick, onMounted, onBeforeUnmount, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Badge, Button, Dropdown, FileUploadHandler, call } from 'frappe-ui'
import IssueCustomerContext from '@/components/Inbox/IssueCustomerContext.vue'
import IssueHistoryPanel from '@/components/Inbox/IssueHistoryPanel.vue'
import IssueConversationList from '@/components/Inbox/IssueConversationList.vue'
import ConversationList from '@/components/Inbox/ConversationList.vue'
import ConversationActions from '@/components/Inbox/ConversationActions.vue'
import ConversationSearchButton from '@/components/Inbox/ConversationSearchButton.vue'
import MessageBubble from '@/components/Inbox/MessageBubble.vue'
import ConversationComposerFrame from '@/components/Inbox/ConversationComposerFrame.vue'
import DaySeparator from '@/components/Inbox/DaySeparator.vue'
import ConversationHeaderFrame from '@/components/Inbox/ConversationHeaderFrame.vue'
import EmptyStateIllustration from '@/components/Common/EmptyStateIllustration.vue'
import { clock } from '@/utils/format'
import { useSocket } from '@/data/socket'
import { translate as __ } from '@/translation'
import { invalidateReplyAlerts } from '@/data/notifications'
import { session } from '@/data/session'
import { startInbox, setFilters, STATUSES, counts, labels, quickReplies, fillQuickReply } from '@/data/inbox'
const props = defineProps({ compact: Boolean })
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
const canReply = computed(() => !!detail.value && detail.value.assigned_to === currentUser && detail.value.status !== 'Resolved')
let accessGeneration = 0
const timeline = ref(null)
function scrollEnd() { if (timeline.value) timeline.value.scrollTop = timeline.value.scrollHeight }
const issueRevision = ref(0), reading = ref(false), keepUnread = ref(false), listOpen = ref(true)
const searching = ref(false), threadQuery = ref(''), searchResults = ref([]), searchBusy = ref(false), searchDone = ref(false)
const contextRevision = ref(0)
const canManage = computed(() => !!detail.value && (session.user.is_admin || detail.value.assigned_to === currentUser))
const sidebarTabs = [
  {value:'context', label:__('Customer'), icon:'lucide-contact'},
  {value:'history', label:__('History'), icon:'lucide-history'},
  {value:'', label:__('Details'), icon:'lucide-settings-2'},
]
const activeTab = computed(() => ['context','history'].includes(panelMode.value) ? panelMode.value : '')
const statusMenu = computed(() => [
  ...(detail.value?.status !== 'Open' ? [{label: __('Open'), icon: 'lucide-circle', onClick: () => perform('status',{value:'Open'})}] : []),
  ...(detail.value?.status !== 'Pending' ? [{label: __('Pending'), icon: 'lucide-clock', onClick: () => perform('status',{value:'Pending'})}] : []),
  {label: __('Resolve'), icon: 'lucide-circle-check', onClick: () => openPanel('resolve')},
])
const headerActions = computed(() => [
  {label: __('Customer details'), icon: 'lucide-contact', onClick: () => openPanel('context')},
  {label: __('Conversation history'), icon: 'lucide-history', onClick: () => openPanel('history')},
  {label: __('Details and assignment'), icon: 'lucide-settings-2', onClick: () => openPanel('')},
  {label: __('Related conversations'), icon: 'lucide-link', onClick: () => openPanel('related')},
  {label: __('New conversation'), icon: 'lucide-plus', onClick: () => openPanel('new_conversation')},
  ...(detail.value?.status !== 'Resolved' ? [{label: __('Split messages'), icon: 'lucide-split', onClick: () => openPanel('split')}] : []),
  {label: __('Activity'), icon: 'lucide-history', onClick: () => openPanel('activity')},
  {label: __('Notes and follow-ups'), icon: 'lucide-calendar-clock', onClick: () => openPanel('notes')},
  {label: __('Call history'), icon: 'lucide-phone', onClick: () => openPanel('calls')},
  ...(canReply.value ? [
    {label: __('Start or stop flow'), icon: 'lucide-workflow', onClick: () => openPanel('flows')},
    {label: __('Labels'), icon: 'lucide-tag', onClick: () => openPanel('labels')},
    {label: __('Request callback'), icon: 'lucide-phone-outgoing', onClick: () => openPanel('invite')},
  ] : []),
])
const labelDraft = ref([]), quickOpen = ref(false)
function chooseQuick(item) {
  const text = fillQuickReply(item.message, detail.value || {})
  draft.value = (draft.value + (draft.value ? '\n' : '') + text).slice(0,4096)
  quickOpen.value = false
}
const activityRows = ref([]), snoozeAt = ref(''), mediaUrl = ref('')
function normalizeStatus(value) { const v = String(value || '').toLowerCase(); return v === 'success' ? 'sent' : v }
function refreshLists() { issueRevision.value++; void loadList(); counts.fetch() }
function refreshAfterAction() { contextRevision.value++; void loadThread(selected.value); refreshLists() }
async function acknowledge(supervisor = false) {
  const name = selected.value, generation = threadGeneration, latest = messages.value.at(-1)?.name
  if (!latest || reading.value || reviewMode.value || !detail.value?.issue_unread_count || document.visibilityState !== 'visible') return
  if (!supervisor && detail.value.assigned_to !== currentUser) return
  reading.value = true
  invalidateReplyAlerts()
  try {
    const ok = await call(api + 'mark_read', {name, latest, supervisor_confirm: supervisor ? 1 : 0})
    if (!disposed && ok) {
      invalidateReplyAlerts()
      if (name === selected.value && generation === threadGeneration && detail.value) detail.value.issue_unread_count = 0
      refreshLists()
    }
  } catch { if (supervisor && name === selected.value) error.value = __('Could not mark this conversation read. Refresh and try again.') }
  finally { reading.value = false; if (!disposed && generation !== threadGeneration) void acknowledge() }
}
async function searchThread() {
  const name = selected.value, generation = threadGeneration, query = threadQuery.value.trim()
  if (!name || !query || searchBusy.value) return
  searchBusy.value = true; searchDone.value = false; searchResults.value = []
  try {
    const result = await call(api + 'search_messages', {name, query})
    if (!disposed && name === selected.value && generation === threadGeneration && searching.value) {
      searchResults.value = result || []; searchDone.value = true
    }
  } catch { if (!disposed && name === selected.value) { searchDone.value = true; searchResults.value = [] } }
  finally { searchBusy.value = false }
}
async function openPanel(mode) {
  if (!detail.value || reviewMode.value) return
  showDetails.value = true
  if (mode !== 'split') chosen.value = []
  panelMode.value = mode
  actionError.value = ''
  if (mode === 'context' || mode === 'history') { contextRevision.value++; return }
  if (mode === '') return loadAssignmentChoices()
  if (mode === 'related') return openRelated()
  if (mode === 'labels') { labelDraft.value = [...(detail.value.labels || [])]; if (!labels.data) labels.fetch(); return }
  if (mode === 'flows') return openFlows()
  if (mode === 'notes') return openNotes()
  if (mode === 'calls') return openCalls()
  if (mode === 'invite') inviteDraft.value = __('Please call me when you are available.')
  if (mode === 'activity') {
    const name = selected.value, generation = threadGeneration
    activityRows.value = []
    try {
      const result = await call(api + 'activity', {name})
      if (!disposed && name === selected.value && generation === threadGeneration && panelMode.value === 'activity') activityRows.value = result || []
    } catch { if (name === selected.value) actionError.value = __('Could not load activity.') }
  }
}
async function reactTo(item, emoji) {
  const name = selected.value
  if (!canReply.value || reviewMode.value || !name || mutating.value) return
  mutating.value = true
  try {
    await call(api + 'react', {name, message: item.name, emoji})
    if (!disposed && name === selected.value) await loadThread(name)
  } catch { if (name === selected.value) error.value = __('Reaction could not be sent.') }
  finally { mutating.value = false }
}
function clearTransient() {
  accessGeneration++
  contextRevision.value++; quickOpen.value = false; keepUnread.value = false; searching.value = false; threadQuery.value = ''; searchResults.value = []; searchDone.value = false; activityRows.value = []; mediaUrl.value = ''
}
function keydown(event) {
  if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'f' && detail.value && !reviewMode.value) {
    event.preventDefault(); searching.value = true
  }
}
function visibleRead() { if (document.visibilityState === 'visible') void acknowledge() }

const showDetails = ref(!props.compact && window.innerWidth >= 1280), subjectDraft = ref(''), newSubject = ref(''), panelMode = ref('context')
const teams = ref([]), teamAgents = ref([]), teamDraft = ref(''), ownerDraft = ref('')
const relatedRows = ref([]), chosen = ref([]), quoted = ref(null), mutating = ref(false), actionError = ref('')
const unmatchedMode = ref(false), unmatchedRows = ref([]), moreUnmatched = ref(false)
const reviewMode = ref(false), reviewCount = ref(0), reviewSnapshot = ref(null), reviewConfirm = ref(''), approvalOpen = ref(false)
const inviteDraft = ref(''), callRows = ref([])
const flowOptions = ref([]), flowActive = ref(null), flowSelected = ref('')
async function openFlows() {
  panelMode.value = 'flows'
  flowOptions.value = []; flowActive.value = null; flowSelected.value = ''
  const name = selected.value, generation = threadGeneration
  try {
    const data = await call(api + 'flow_options', {name})
    if (disposed || name !== selected.value || generation !== threadGeneration || panelMode.value !== 'flows') return
    flowOptions.value = data.flows || []; flowActive.value = data.active || null
  } catch { if (name === selected.value) actionError.value = __('Could not load published flows.') }
}
async function flowAction(method) {
  const name = selected.value
  if (!name || mutating.value) return
  const choice = flowOptions.value.find(item => item.name === flowSelected.value)
  if (method === 'start_flow' && !choice) return
  mutating.value = true; actionError.value = ''
  try {
    const data = await call(api + method, {name, ...(choice && method === 'start_flow' ? {flow:choice.name,expected_version:choice.version} : {})})
    if (disposed || name !== selected.value) return
    if (data.status === 'Failed') actionError.value = __('The flow failed. Check execution logs before retrying.')
    await loadThread(name)
    await openFlows()
  } catch { if (name === selected.value) actionError.value = __('Flow action failed. Refresh and check assignment and flow version.') }
  finally { mutating.value = false }
}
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
    refreshLists()
  } catch { if (name === selected.value) error.value = __('Template could not be sent.') }
  finally { sending.value = false }
}
const search = ref('')
function toggleUnmatched() {
  unmatchedMode.value = !unmatchedMode.value
  select(null)
  if (unmatchedMode.value) void loadUnmatched()
  else { unmatchedRows.value = []; refreshLists() }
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
  searchTimer = setTimeout(() => { rows.value = []; refreshLists() }, 250)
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
    refreshLists()
  } catch (e) { if (name === selected.value) actionError.value = e?.messages?.[0] || __('Historical approval failed. Check shared files and staged history.') }
  finally { mutating.value = false }
}
async function toggleDetails() {
  showDetails.value = !showDetails.value
  if (!showDetails.value || !detail.value) return
  if (panelMode.value === 'context' || panelMode.value === 'history') { contextRevision.value++; return }
  await loadAssignmentChoices()
}
async function loadAssignmentChoices() {
  if (!detail.value || !canManage.value || !showDetails.value) return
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
    if (data.transferred) { select(null); rows.value = []; refreshLists(); return }
    if (data.conversation?.name !== name) select(data.conversation?.name || null)
    else { await loadThread(name); if (showDetails.value) await loadAssignmentChoices() }
    refreshLists()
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
    refreshLists()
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
async function loadThread(name, preserve = false) {
  const generation = ++threadGeneration
  const previous = preserve && detail.value?.name === name ? messages.value : []
  if (!preserve) { detail.value = null; messages.value = [] }
  moreMessages.value = false
  olderLoading.value = false
  error.value = ''
  if (!name) {
    threadLoading.value = false
    return
  }
  threadLoading.value = !preserve
  try {
    const result = await call(api + (reviewMode.value ? 'review_thread' : 'thread'), { name, limit: 40 })
    if (disposed || generation !== threadGeneration || name !== selected.value) return
    detail.value = result.conversation
    if (reviewMode.value) { reviewCount.value = result.staged_count; reviewSnapshot.value = result.snapshot }
    assignee.value = detail.value.assigned_to || ''
    const fresh = [...(result.messages || [])].reverse()
    const older = fresh[0]?.creation ? previous.filter(item => String(item.creation) < String(fresh[0].creation)) : []
    messages.value = [...older, ...fresh]
    moreMessages.value = fresh.length === 40
    subjectDraft.value = detail.value.subject || ''
    if (!reviewMode.value) void loadAgents(name)
  } catch {
    if (generation === threadGeneration && !disposed) {
      error.value = __('This conversation is unavailable or no longer assigned to you.')
      detail.value = null
      messages.value = []
      clearTransient()
    }
  } finally {
    if (generation === threadGeneration && !disposed) { threadLoading.value = false; await nextTick(); scrollEnd(); if (!reviewMode.value) void acknowledge() }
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
    if (result.transferred) { select(null); rows.value = []; refreshLists(); return }
    detail.value = result.conversation
    assignee.value = detail.value.assigned_to || ''
    refreshLists()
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
    const file = selectedFile.value, generation = accessGeneration
    if (file) {
      const uploader = new FileUploadHandler()
      const uploaded = await uploader.upload(file, {upload_endpoint: '/api/method/onechat.whatsapp.message.upload_whatsapp_attachment', private: true, doctype: 'OneChat Conversation', docname: name})
      if (disposed || name !== selected.value || generation !== accessGeneration || detail.value?.assigned_to !== currentUser) return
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
    refreshLists()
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
  refreshLists()
}
function revokeAndRefresh() {
  clearTransient()
  teamRequest++
  approvalOpen.value = false
  reviewConfirm.value = ''
  panelMode.value = 'context'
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
function onIssueMessage(event) {
  refreshLists()
  if (event?.issue === selected.value && !reviewMode.value) void loadThread(selected.value, !!detail.value)
}
function refresh() {
  // Revoke rendered history immediately; late responses from an earlier
  // selection or assignment must not repopulate it.
  rows.value = []
  refreshLists()
  void loadThread(selected.value)
}
watch(
  () => route.params.issue,
  (name) => {
    selected.value = name || null
    clearTransient()
    approvalOpen.value = false
    reviewConfirm.value = ''
    panelMode.value = panelMode.value === 'history' ? 'history' : 'context'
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
  refreshLists()
  socket.on('onechat_access_changed', revokeAndRefresh)
  socket.on('onechat_issue_message', onIssueMessage)
  document.addEventListener('visibilitychange', visibleRead)
  document.addEventListener('keydown', keydown)
  socket.on('connect', revokeAndRefresh)
})
onBeforeUnmount(() => {
  disposed = true
  clearTimeout(searchTimer)
  teamRequest++
  listGeneration++
  threadGeneration++
  socket.off('onechat_access_changed', revokeAndRefresh)
  socket.off('onechat_issue_message', onIssueMessage)
  document.removeEventListener('visibilitychange', visibleRead)
  document.removeEventListener('keydown', keydown)
  socket.off('connect', revokeAndRefresh)
  rows.value = []
  messages.value = []
  detail.value = null
  draft.value = ''
  agents.value = []
})
</script>

