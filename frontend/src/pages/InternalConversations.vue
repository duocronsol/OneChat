<template>
  <AppHeader v-if="!compact||!selected" :title="__('Conversations')">
    <template #actions>
      <Button v-if="publicChannels && (!compact || !selected)" variant="subtle" icon-left="lucide-hash" :label="__('Browse channels')" @click="openChannels" />
      <Button v-if="enabled && (!compact || !selected)" icon-left="lucide-plus" variant="solid" :label="__('New conversation')" @click="showCreate" />
    </template>
  </AppHeader>
  <div v-if="!enabled" class="flex flex-1 flex-col gap-3 p-6 text-sm text-ink-gray-6">
    <p v-if="checking">{{ __('Checking internal collaboration availability…') }}</p>
    <p v-else>{{ __('Internal collaboration is not enabled for this site or user.') }}</p>
    <ErrorMessage :message="error" />
  </div>
  <div v-else class="flex min-h-0 flex-1">
    <ConversationList v-if="!compact||!selected" :active-internal="selected" :compact="compact" class="min-w-0" :class="compact?'flex-1':'w-72 shrink-0 border-r 2xl:w-80'" />
    <section v-if="selected" class="flex min-h-0 min-w-0 flex-1 flex-col bg-surface-base">
      <ConversationHeaderFrame :compact="compact">
        <template #navigation>
        <Button v-if="compact" icon="lucide-arrow-left" variant="ghost" :label="__('Back')" @click="router.push({name:'Inbox',query:route.query})" />
        </template>
        <template #avatar>
        <Avatar v-if="detail?.kind==='DM'" :label="detail.title" size="lg" />
        <span v-else :class="detail?.kind==='Channel'?'lucide-hash':'lucide-users'" class="size-5 text-ink-gray-6" aria-hidden="true"/>
        </template>
        <template #identity>
          <p class="truncate text-base font-medium">{{ detail?.title||__('Conversation') }}</p>
          <p v-if="detail" class="text-xs text-ink-gray-5">{{ detail.members.length }} {{ __('members') }} · {{ __(detail.kind==='Channel'?(channelKindLabel(detail.channel_visibility)):detail.kind) }}<span v-if="syncState&&syncState.state!=='off'"> · {{ __('Sync pending') }}</span></p>
        </template>
        <template #actions>
        <ConversationSearchButton v-if="detail" :compact="compact" :active="searchOpen" @toggle="toggleConversationSearch"/>
        <Dropdown v-if="detail" :options="preferenceOptions" align="end">
          <Button icon="lucide-ellipsis" variant="ghost" :label="__('Conversation preferences')" />
        </Dropdown>
        <Button v-if="detail" icon="lucide-users" variant="ghost" :label="__('Members')" @click="showMembers" />
        <Button v-if="detail?.kind==='DM'" icon="lucide-phone" variant="ghost" :disabled="!internalCall.enabled.value||internalCall.busy.value||dialPending||!!internalCall.active.value" :label="internalCall.enabled.value?__('Call agent'):__(readinessLabel(internalCall.reason.value))" :tooltip="internalCall.enabled.value?__('Call agent'):__(readinessLabel(internalCall.reason.value))" @click="dialMember" />
        <Button v-if="detail&&detail.kind!=='DM'&&conference.enabled.value" icon="lucide-users-round" variant="ghost" :label="__('Start conference')" :disabled="conference.busy.value||!!conference.active.value||microphoneBusy" @click="showConference"/>
        </template>
      </ConversationHeaderFrame>
      <DMSyncPanel v-if="syncOpen&&syncState&&detail?.kind==='DM'" :key="selected" :thread="selected" :sync="syncState" @close="syncOpen=false" @changed="syncChanged"/>
      <ErrorMessage class="px-3 py-1" :message="threadError" />
      <p v-if="actionNotice" role="status" class="px-3 py-1 text-xs text-ink-gray-6">{{ actionNotice }}</p>
      <div ref="scroller" class="min-h-0 flex-1 overflow-auto px-3 py-4 sm:px-6" @scroll="onScroll">
        <div v-if="threadBusy&&!detail" class="text-sm text-ink-gray-5">{{ __('Loading conversation…') }}</div>
        <div v-if="detail" class="mx-auto flex max-w-3xl flex-col gap-3">
          <Button v-if="threadNext" variant="ghost" :label="__('Load older messages')" :loading="threadBusy" @click="loadThread(true)" />
          <div v-if="!timeline.length" class="py-12 text-center text-sm text-ink-gray-5">{{ __('Start the conversation with a message.') }}</div>
          <div v-for="row in timeline" :key="row.name" :data-activity="row.name">
            <div v-if="row.kind==='Message'" class="flex gap-2" :class="row.self?'justify-end':'justify-start'">
              <Avatar v-if="!row.self" :label="row.author" size="md" class="shrink-0"/>
              <div class="max-w-[85%] rounded-6 px-3 py-2" :class="row.self?'bg-surface-gray-3':'bg-surface-gray-2'">
                <p class="text-xs font-medium text-ink-gray-6">{{ row.self?__('You'):row.author }}</p>
                <div v-if="row.reply" class="mb-2 border-l-2 border-outline-gray-3 pl-2 text-xs text-ink-gray-6">
                  <span class="font-medium">{{ __('Reply') }}</span>
                  <p class="whitespace-pre-wrap break-words">{{ row.reply.body }}</p>
                </div>
                <Badge v-if="row.mentioned" theme="blue" size="sm">{{ __('Mentioned you') }}</Badge>
                <p class="whitespace-pre-wrap break-words text-sm text-ink-gray-9">{{ row.body }}</p>
                <InternalAttachment v-if="row.attachment" :thread="selected" :name="row.name" :attachment="row.attachment" />
                <div class="mt-2 flex flex-wrap items-center gap-1">
                  <Button v-for="reaction in row.reactions" :key="reaction.reaction" size="sm"
                    :variant="reaction.mine?'subtle':'ghost'" :aria-pressed="reaction.mine" :label="reactionLabel(reaction.reaction)+' '+reaction.count"
                    :disabled="reactionBusy" @click="react(row,reaction.reaction,!reaction.mine)" />
                  <Button size="sm" variant="ghost" icon="lucide-reply" :label="__('Reply')" @click="beginReply(row)" />
                  <Dropdown :options="reactionOptions(row)" align="start">
                    <Button size="sm" variant="ghost" icon="lucide-smile" :label="__('React')" :disabled="reactionBusy" />
                  </Dropdown>
                </div>
                <div class="mt-1 flex flex-wrap items-center justify-end gap-x-2 gap-y-1 text-2xs text-ink-gray-5">
                  <MirrorDeliveryIndicator :counts="row.mirror_delivery"/>
                  <span>{{ formatDateTime(row.creation) }}</span>
                </div>
              </div>
            </div>
            <div v-else-if="['Call','Conference'].includes(row.kind)" class="flex items-center gap-3 rounded-6 border border-outline-gray-2 p-3">
              <span class="lucide-phone size-5 text-ink-gray-6" aria-hidden="true"/>
              <div><p class="text-sm font-medium">{{ __(row.kind==='Conference'?'Conference call':'Internal call') }} · {{ __(row.call_status||'Unknown') }}</p><p class="text-xs text-ink-gray-5">{{ formatDateTime(row.creation) }}</p></div>
            </div>
            <div v-else-if="['Sync requested','Sync consented','Sync disabled'].includes(row.kind)" class="mx-auto max-w-lg text-center text-xs text-ink-gray-5">
              <span class="lucide-refresh-cw size-3 inline-block align-middle"/> {{ row.self?__('You'):row.author }} · {{ __(syncEventLabels[row.kind]) }} · {{ formatDateTime(row.creation) }}
            </div>
            <div v-else class="mx-auto max-w-lg text-center text-xs text-ink-gray-5">
              <p>{{ membershipEventLabel(row) }} · {{ formatDateTime(row.creation) }}</p>
              <p v-if="row.membership_audit?.previous_role||row.membership_audit?.new_role" class="mt-0.5">{{ [row.membership_audit.previous_role,row.membership_audit.new_role].filter(Boolean).map(r=>__(r)).join(' → ') }}</p>
            </div>
          </div>
        </div>
      </div>
      <div v-if="detail?.can_post===false" class="shrink-0 border-t p-3 text-center text-sm text-ink-gray-5">{{ __('Both participants must reopen this direct conversation before sending.') }}</div>
      <div v-else-if="detail" class="shrink-0 bg-surface-base px-3 pb-3 pt-1 sm:px-6 sm:pb-4">
        <ConversationComposerFrame class="mx-auto max-w-3xl">
          <div v-if="replyTo || mentionUsers.length || pendingFile || recorder.recording.value" class="space-y-2 px-3 pt-3">
            <div v-if="replyTo" class="flex items-center gap-2 rounded-md border-l-2 border-outline-gray-4 bg-surface-gray-2 px-3 py-2">
              <span class="lucide-reply size-4 shrink-0 text-ink-gray-5" aria-hidden="true"/>
              <div class="min-w-0 flex-1 text-xs"><p class="font-medium">{{ __('Replying to') }} {{ replyTo.author }}</p><p class="truncate text-ink-gray-6">{{ replyTo.body || __('Attachment') }}</p></div>
              <Button variant="ghost" size="sm" icon="lucide-x" :label="__('Cancel reply')" :disabled="sending" @click="replyTo=null" />
            </div>
            <div v-if="mentionUsers.length" class="flex flex-wrap gap-1">
              <Button v-for="person in mentionUsers" :key="person.user" size="sm" variant="subtle" :label="'@'+person.name" icon-right="lucide-x" :disabled="sending" @click="toggleMention(person)" />
            </div>
            <div v-if="pendingFile" class="flex flex-wrap items-center gap-2 rounded-md bg-surface-gray-2 p-2">
              <span :class="isVoiceNote?'lucide-mic':'lucide-paperclip'" class="size-4 shrink-0 text-ink-gray-6"/>
              <div class="min-w-0 flex-1"><p class="truncate text-sm font-medium">{{ pendingFile.name }}</p><p class="text-xs text-ink-gray-5">{{ __('Ready to send') }} · {{ Math.ceil(pendingFile.size/1024) }} KiB</p></div>
              <audio v-if="voicePreview" :src="voicePreview" controls class="h-8 w-full max-w-[240px]" />
              <Button variant="ghost" icon="lucide-x" :label="__('Remove attachment')" :disabled="sending" @click="clearFile"/>
            </div>
            <div v-if="recorder.recording.value" class="flex items-center gap-2 rounded-md bg-surface-gray-2 px-3 py-2" role="status">
              <span class="size-2 rounded-full bg-red-500"/><span class="flex-1 text-sm">{{ __('Recording') }} · {{ recorder.seconds.value }}s</span>
              <Button size="sm" variant="ghost" :label="__('Cancel')" @click="recorder.cancel"/>
              <Button size="sm" variant="solid" :label="__('Stop')" @click="recorder.stop"/>
            </div>
          </div>
          <ErrorMessage v-if="composerError" class="px-3 pt-2" :message="composerError"/>
          <textarea ref="composerInput" v-model="draft" rows="1" maxlength="4000" :aria-label="__('Message')" :placeholder="composerPlaceholder"
            class="block min-h-[56px] max-h-[180px] w-full resize-none rounded-t-xl border-0 bg-transparent px-3 py-3 text-sm leading-6 text-ink-gray-9 placeholder:text-ink-gray-5 focus:outline-none focus:ring-0 disabled:opacity-60"
            :disabled="sending" @keydown="composerKeydown" @paste="pasteAttachment"/>
          <template #tools>
              <input v-if="attachmentsEnabled" ref="fileInput" type="file" class="hidden" @change="chooseFile"/>
              <Button v-if="attachmentsEnabled" variant="ghost" icon="lucide-paperclip" :label="__('Attach file')" :tooltip="__('Attach file')" :disabled="sending||recorder.recording.value||recorder.requesting.value||!!pendingFile" @click="fileInput?.click()"/>
              <Button v-if="attachmentsEnabled" variant="ghost" icon="lucide-mic" :label="__('Record voice message')" :tooltip="microphoneBusy?__('Microphone is in use by a call'):__('Record voice message')" :disabled="sending||recorder.recording.value||recorder.requesting.value||!!pendingFile||microphoneBusy" @click="recorder.start"/>
              <Button variant="ghost" icon="lucide-message-square-quote" :label="__('Quick replies')" :tooltip="__('Quick replies')" :disabled="sending" @click="openQuickReplies"/>
              <Dropdown :options="mentionOptions" align="start" side="top">
                <Button variant="ghost" icon="lucide-at-sign" :label="__('Mention a member')" :tooltip="__('Mention a member')" :disabled="sending||!mentionOptions.length" />
              </Dropdown>
              <span v-if="draft.length>=3600" class="text-2xs tabular-nums text-ink-gray-5">{{ draft.length }}/4000</span>
          </template>
          <template #actions>
              <span class="hidden text-2xs text-ink-gray-5 lg:inline">{{ __('Shift + Enter for a new line') }}</span>
              <Button class="!rounded-lg" icon-left="lucide-send-horizontal" variant="solid" :label="__('Send')" :loading="sending" :disabled="!canSend" @click="send" />
          </template>
        </ConversationComposerFrame>
      </div>
    </section>
    <div v-else-if="!compact" class="flex flex-1 items-center justify-center p-6 text-center text-sm text-ink-gray-5">{{ __('Choose an internal conversation or start a new one.') }}</div>
  </div>
  <ResponsiveDialog v-model:open="conferenceOpen" :title="__('Start conference')" size="sm">
    <div class="space-y-2">
      <p class="text-sm text-ink-gray-6">{{ __('Choose up to three conversation members. Each must accept before hearing audio.') }}</p>
      <label v-for="person in conferenceMembers" :key="person.user" class="flex items-center gap-2 rounded-md border p-2 text-sm">
        <input type="checkbox" :checked="conferenceSelected.includes(person.user)" :disabled="conferenceSelected.length>=3&&!conferenceSelected.includes(person.user)" @change="toggleConference(person.user)"/>
        <span>{{ person.name }}</span>
      </label>
      <ErrorMessage :message="conference.error.value"/>
      <Button class="w-full" theme="green" variant="solid" :label="__('Start conference')" :disabled="!conferenceSelected.length" :loading="conference.busy.value" @click="startConference"/>
    </div>
  </ResponsiveDialog>
  <ResponsiveDialog v-model:open="searchOpen" :title="__('Search conversation')" size="md">
    <div class="flex flex-col gap-3">
      <div class="flex gap-2">
        <FormControl v-model="searchQuery" type="text" class="min-w-0 flex-1" :placeholder="__('Search messages…')" @keydown.enter="searchMessages(false)"/>
        <Button variant="solid" :label="__('Search')" :disabled="searchQuery.trim().length<2" :loading="searchBusy" @click="searchMessages(false)"/>
      </div>
      <ErrorMessage :message="searchError"/>
      <div v-if="searched&&!searchRows.length&&!searchBusy" class="py-4 text-center text-sm text-ink-gray-5">{{ __('No matching messages.') }}</div>
      <div class="max-h-80 overflow-auto">
        <div v-for="row in searchRows" :key="row.name" class="border-b border-outline-gray-1 px-1 py-3">
          <div class="flex justify-between gap-2 text-xs"><span class="font-medium">{{ row.author }}</span><span class="text-ink-gray-5">{{ formatDateTime(row.creation) }}</span></div>
          <p class="mt-1 whitespace-pre-wrap break-words text-sm">{{ row.body }}</p>
          <Button v-if="timeline.some(r=>r.name===row.name)" variant="ghost" size="sm" :label="__('Go to message')" @click="jumpToMessage(row.name)"/>
        </div>
      </div>
      <Button v-if="searchNext" variant="subtle" :label="__('More results')" :loading="searchBusy" @click="searchMessages(true)"/>
      <p class="text-xs text-ink-gray-5">{{ __('Search covers messages you are authorized to see, including attachment captions.') }}</p>
    </div>
  </ResponsiveDialog>
  <ResponsiveDialog v-model:open="creating" :title="__('New conversation')" size="md">
    <div class="flex flex-col gap-3">
      <FormControl type="select" v-model="createKind" :label="__('Type')" :options="kindOptions" />
      <FormControl v-if="createKind!=='DM'" v-model="groupTitle" :label="__('Name')" type="text" />
      <FormControl v-if="policyKind" type="select" v-model="channelTeam" :label="__(policyLabels[policyKind])" :options="teamOptions" :disabled="policyBusy" />
      <p v-if="policyKind&&policyBusy" class="text-xs text-ink-gray-5">{{ __('Loading eligible options…') }}</p>
      <p v-else-if="policyKind&&!channelTeams.length" class="text-xs text-ink-gray-5">{{ __('No eligible options are available.') }}</p>
      <FormControl v-if="!directoryKind" v-model="agentQuery" type="text" :placeholder="__('Search agents')" />
      <ErrorMessage :message="dialogError" />
      <div v-if="!directoryKind" class="max-h-64 overflow-auto">
        <button v-for="agent in availableAgents" :key="agent.user" type="button"
          class="flex w-full items-center gap-2 rounded-4 p-2 text-left hover:bg-surface-gray-2"
          :aria-pressed="chosen.includes(agent.user)" @click="selectAgent(agent.user)">
          <Avatar :label="agent.name" size="md"/><span class="min-w-0 flex-1 truncate text-sm">{{ agent.name }}</span>
          <span v-if="chosen.includes(agent.user)" class="lucide-check size-4 text-ink-green-7" aria-hidden="true"/>
        </button>
      </div>
      <p v-if="policyKind" class="text-xs text-ink-gray-5">{{ __('Only employees meeting this restriction may discover and join. Losing eligibility revokes membership.') }}</p>
      <p v-else-if="createKind==='Public'" class="text-xs text-ink-gray-5">{{ __('Eligible employees can discover and join. Messages before joining remain private.') }}</p>
      <p v-else-if="createKind!=='DM'" class="text-xs text-ink-gray-5">{{ __('Only invited members can see this conversation.') }}</p>
    </div>
    <template #actions>
      <Button variant="solid" :label="__('Open conversation')" :loading="dialogBusy" :disabled="(!directoryKind&&!chosen.length) || (policyKind&&(!channelTeam||policyBusy)) || (createKind!=='DM'&&!groupTitle.trim())" @click="createConversation"/>
    </template>
  </ResponsiveDialog>
  <ResponsiveDialog v-model:open="channelsOpen" :title="__('Browse channels')" size="md">
    <div class="flex flex-col gap-3">
      <div class="flex gap-2"><FormControl v-model="channelQuery" class="flex-1" :placeholder="__('Find a channel')" @keydown.enter="findChannels()"/><Button :label="__('Search')" :loading="channelBusy" @click="findChannels()"/></div>
      <div class="flex flex-wrap items-center gap-2">
        <FormControl v-model="channelVisibilityFilter" type="select" :options="channelFilters" :label="__('Visibility')"/>
        <label class="flex items-center gap-2 text-sm"><input type="checkbox" v-model="channelJoinedOnly"/>{{ __('Joined only') }}</label>
      </div>
      <ErrorMessage :message="channelError"/>
      <p v-if="!channelBusy&&!channelRows.length" class="text-sm text-ink-gray-5">{{ __('No discoverable channels found.') }}</p>
      <div v-for="channel in channelRows" :key="channel.name" class="flex items-center gap-2 border-b border-outline-gray-1 py-2">
        <span class="lucide-hash size-4 text-ink-gray-5"/><div class="min-w-0 flex-1"><p class="truncate text-sm">{{ channel.title }}</p><p class="text-xs text-ink-gray-5">{{ __(channelKindLabel(channel.visibility)) }}</p></div>
        <Button variant="subtle" :label="channel.joined?__('Open'):__('Join')" :disabled="channelBusy" @click="joinChannel(channel)"/>
      </div>
      <Button v-if="channelNext" :label="__('More channels')" :loading="channelBusy" @click="findChannels(true)"/>
      <p class="text-xs text-ink-gray-5">{{ __('Joining starts a new membership. Earlier messages are not shared.') }}</p>
    </div>
  </ResponsiveDialog>
  <ResponsiveDialog v-model:open="membersOpen" :title="__('Conversation members')" size="md">
    <div v-if="detail" class="flex flex-col gap-3">
      <ErrorMessage :message="dialogError" />
      <div v-for="member in detail.members" :key="member.user" class="flex items-center gap-2">
        <Avatar :label="member.name" size="md"/>
        <div class="min-w-0 flex-1"><p class="truncate text-sm">{{ member.name }}</p><p class="text-xs text-ink-gray-5">{{ __(member.role) }}</p></div>
        <Button v-if="canManage&&!member.self&&member.role!=='Owner'&&(isOwner||member.role==='Member')" variant="ghost" :label="__('Remove')" :disabled="dialogBusy" @click="changeMember(member.user,false)" />
        <Dropdown v-if="isOwner&&!member.self&&detail.kind!=='DM'" :options="roleOptions(member)" align="end"><Button variant="ghost" icon="lucide-ellipsis" :label="__('Member permissions')" /></Dropdown>
      </div>
      <Button v-if="detail.can_recover_owner" variant="subtle" icon-left="lucide-shield" :label="__('Recover ownership')" @click="govern('recover_ownership',{},__('Recover ownership?'))" />
      <Button v-if="detail.kind!=='DM'&&!isOwner" variant="subtle" icon-left="lucide-log-out" :label="__('Leave conversation')" @click="leaveConversation"/>
      <Button v-if="detail.kind==='DM'" variant="subtle" icon-left="lucide-user-plus" :label="__('Add people in a group')" @click="showExpansion"/>
      <template v-if="canManage">
        <div class="border-t pt-3 text-sm font-medium">{{ __('Add members') }}</div>
        <FormControl v-model="agentQuery" type="text" :placeholder="__('Search agents')" />
        <div class="max-h-40 overflow-auto">
          <button v-for="agent in availableAgents.filter(a=>!detail.members.some(m=>m.user===a.user))" :key="agent.user" type="button"
            :disabled="dialogBusy" class="flex w-full items-center gap-2 rounded-4 p-2 text-left hover:bg-surface-gray-2" @click="changeMember(agent.user,true)">
            <Avatar :label="agent.name" size="md"/><span class="flex-1 truncate text-sm">{{ agent.name }}</span><span class="lucide-plus size-4" aria-hidden="true"/>
          </button>
        </div>
        <p class="text-xs text-ink-gray-5">{{ __('New members see activity from the time they join.') }}</p>
      </template>
    </div>
  </ResponsiveDialog>
  <NativeQuickReplies v-if="detail" :key="selected" :thread="selected" v-model:open="quickReplyOpen" @choose="chooseQuickReply"/>
  <ResponsiveDialog v-model:open="expansionOpen" :title="__('Expand conversation')" size="md">
    <div class="flex flex-col gap-3">
      <p class="text-sm text-ink-gray-6">{{ __('Start a private group with the selected members. The original direct message and its history stay private.') }}</p>
      <FormControl v-model="expansionQuery" type="text" :placeholder="__('Search agents')"/>
      <div class="max-h-40 overflow-auto">
        <button v-for="agent in expansionAgents" :key="agent.user" type="button" class="flex w-full items-center gap-2 rounded-4 p-2 text-left hover:bg-surface-gray-2" :aria-pressed="expansionUsers.includes(agent.user)" :disabled="expansionBusy" @click="toggleExpansion(agent.user)">
          <Avatar :label="agent.name" size="sm"/><span class="flex-1 truncate text-sm">{{ agent.name }}</span><span v-if="expansionUsers.includes(agent.user)" class="lucide-check size-4 text-ink-green-7"/>
        </button>
      </div>
      <ErrorMessage :message="expansionError"/>
      <template v-if="expansionChecked">
        <p v-if="expansionChoices.length" class="text-sm font-medium">{{ __('Existing groups with these exact members') }}</p>
        <button v-for="group in expansionChoices" :key="group.name" type="button" :disabled="expansionBusy" class="flex items-center gap-2 rounded-6 border p-2 text-left" @click="expandConversation(group.name)">
          <span class="lucide-users size-4"/><span class="flex-1 truncate text-sm">{{ group.title }}</span><span class="lucide-arrow-right size-4"/>
        </button>
        <FormControl v-model="expansionTitle" type="text" :label="__('Or create a new private group')"/>
      </template>
    </div>
    <template #actions>
      <Button v-if="!expansionChecked" variant="solid" :label="__('Find matching groups')" :loading="expansionBusy" :disabled="!expansionUsers.length" @click="findExpansion"/>
      <Button v-else variant="solid" :label="__('Create group')" :loading="expansionBusy" :disabled="!expansionTitle.trim()" @click="expandConversation(null)"/>
    </template>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, nextTick, onBeforeUnmount, onMounted, ref, watch } from 'vue'
import { useRoute, useRouter } from 'vue-router'
import { Avatar, Badge, Button, Dropdown, ErrorMessage, FormControl, call } from 'frappe-ui'
import AppHeader from '@/components/Layouts/AppHeader.vue'
import ConversationList from '@/components/Inbox/ConversationList.vue'
import ConversationComposerFrame from '@/components/Inbox/ConversationComposerFrame.vue'
import ConversationHeaderFrame from '@/components/Inbox/ConversationHeaderFrame.vue'
import MirrorDeliveryIndicator from '@/components/Inbox/MirrorDeliveryIndicator.vue'
import NativeQuickReplies from '@/components/Inbox/NativeQuickReplies.vue'
import {formatNativeReply,insertNativeReply} from '@/utils/nativeQuickReply'
import DMSyncPanel from '@/components/Inbox/DMSyncPanel.vue'
import ConversationSearchButton from '@/components/Inbox/ConversationSearchButton.vue'
import {isConversationSearchShortcut} from '@/utils/conversationSearch'
import {reconcileRows,sameSnapshot,accessFailure} from '@/utils/stableRefresh'
import {internalInbox,loadInternal,refreshInternalCounts} from '@/data/internalInbox'
import {inbox,startInbox,setFilters,setActive} from '@/data/inbox'
import {invalidateInternalAlerts} from '@/data/notifications'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { useSocket } from '@/data/socket'
import { useUI } from '@/stores/ui'
import { countLabel, errorMessage, formatDateTime } from '@/utils/format'
import { useInternalCall } from '@/composables/useInternalCall'
import { useConferenceCall } from '@/composables/useConferenceCall'
import { conferenceTargetOptions } from '@/utils/conferenceAudio'
import {readinessLabel} from '@/utils/internalCallReadiness'
import { useVoiceCall } from '@/composables/useVoiceCall'
import InternalAttachment from '@/components/Inbox/InternalAttachment.vue'
import { useInternalRecorder } from '@/composables/useInternalRecorder'
import { MAX_ATTACHMENT_BYTES,encodeAttachment } from '@/utils/internalAttachment'
import { mergeActivity, nonce } from '@/utils/internalConversation'
import {shouldSendOnEnter,composerHeight,clipboardImage} from '@/utils/internalComposer'
import {canCallAgent,presenceMessage} from '@/utils/callPresence'
import { translate as __ } from '@/translation'
const props=defineProps({compact:Boolean})
const route=useRoute(), router=useRouter(), ui=useUI()
const selected=computed(()=>route.params.thread||null)
watch(()=>[route.query.view,route.query.link,route.query.status,route.query.label],([view,link,status,label])=>{setFilters({view:['unread','mine','mentions','overdue','followups','snoozed'].includes(view)?view:'all',link:link||null,status:['open','pending','resolved'].includes(status)?status:null,label:label||null})},{immediate:true})
const enabled=ref(false), checking=ref(true), error=ref('')
const internalCall=useInternalCall(),externalCall=useVoiceCall(),conference=useConferenceCall()
const microphoneBusy=computed(()=>!!internalCall.active.value||internalCall.busy.value||!!externalCall.active.value||externalCall.busy.value||!!conference.active.value||conference.busy.value)
const dialPending=ref(false)
async function dialMember(){
  if(dialPending.value||internalCall.busy.value||internalCall.active.value)return
  const thread=selected.value,g=generation,member=detail.value?.members.find(m=>!m.self)
  if(!member||detail.value?.kind!=='DM')return
  dialPending.value=true
  try{
    const result=await call('onechat.calling.extensions.directory')
    if(!alive||g!==generation||thread!==selected.value||detail.value?.kind!=='DM'||!detail.value?.members.some(m=>!m.self&&m.user===member.user))return
    const target=result.rows.find(r=>r.user===member.user&&r.extension)
    if(!target)throw new Error('Agent extension is unavailable.')
    if(!canCallAgent(target))throw new Error(__(presenceMessage(target)||'Agent is unavailable.'))
    await internalCall.start(target.extension)
    if(g===generation&&internalCall.error.value)threadError.value=internalCall.error.value
  }catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{dialPending.value=false}
}
const detail=ref(null), timeline=ref([]), threadNext=ref(null), threadBusy=ref(false), threadError=ref('')
const conferenceOpen=ref(false),conferenceSelected=ref([])
const conferenceMembers=computed(()=>conferenceTargetOptions(detail.value?.members))
function showConference(){conferenceSelected.value=[];conference.error.value='';conferenceOpen.value=true}
function toggleConference(user){if(conferenceSelected.value.includes(user))conferenceSelected.value=conferenceSelected.value.filter(v=>v!==user);else if(conferenceSelected.value.length<3)conferenceSelected.value=[...conferenceSelected.value,user]}
async function startConference(){if(!selected.value||!conferenceSelected.value.length)return;if(await conference.start(selected.value,[...conferenceSelected.value]))conferenceOpen.value=false}
watch(selected,()=>{conferenceOpen.value=false;conferenceSelected.value=[]})

const draft=ref(''), sending=ref(false), scroller=ref(null), composerInput=ref(null), composerError=ref('')
const quickReplyOpen=ref(false)
let quickReplySelection=[0,0]
function openQuickReplies(){
  if(sending.value||!detail.value)return
  quickReplySelection=[composerInput.value?.selectionStart??draft.value.length,composerInput.value?.selectionEnd??draft.value.length]
  quickReplyOpen.value=true
}
function chooseQuickReply(row){
  if(sending.value||!detail.value||detail.value.can_post===false)return
  const text=formatNativeReply(row.message,detail.value.kind,detail.value.members||[])
  const result=insertNativeReply(draft.value,text,...quickReplySelection)
  if(!result){composerError.value=__('Quick reply exceeds the 4,000 character limit.');return}
  draft.value=result.value
  nextTick(()=>{composerInput.value?.focus();composerInput.value?.setSelectionRange(result.cursor,result.cursor)})
}
const attachmentsEnabled=ref(false),pendingFile=ref(null),fileInput=ref(null),isVoiceNote=ref(false),voicePreview=ref('')
function clearFile(){pendingFile.value=null;isVoiceNote.value=false;if(voicePreview.value)URL.revokeObjectURL(voicePreview.value);voicePreview.value='';sendAttempt=null}
function setFile(file,voice=false){
  if(!detail.value||detail.value.can_post===false||sending.value)return
  if(!file||!file.size||file.size>MAX_ATTACHMENT_BYTES){composerError.value=__('Choose a file up to 4 MiB.');return}
  composerError.value=''
  clearFile();pendingFile.value=file;isVoiceNote.value=voice
  if(voice)voicePreview.value=URL.createObjectURL(file)
}
function chooseFile(event){const file=event.target.files?.[0];event.target.value='';if(file&&!sending.value&&!pendingFile.value&&detail.value&&detail.value.can_post!==false)setFile(file)}
const recorder=useInternalRecorder(file=>setFile(file,true),e=>{composerError.value=errorMessage(e)})
watch(microphoneBusy,v=>{if(v)recorder.cancel()})
const composerPlaceholder=computed(()=>detail.value?.kind==='DM'?__('Message {0}').format(detail.value.title):detail.value?.kind==='Channel'?'# '+detail.value.title:__('Write a message…'))
const canSend=computed(()=>!!detail.value&&detail.value.can_post!==false&&!sending.value&&!recorder.recording.value&&!recorder.requesting.value&&!!(draft.value.trim()||pendingFile.value))
function resizeComposer(){const el=composerInput.value;if(!el)return;el.style.height='auto';el.style.height=composerHeight(el.scrollHeight)+'px'}
watch([draft,composerInput],()=>nextTick(resizeComposer),{flush:'post'})
function composerKeydown(event){if(!shouldSendOnEnter(event))return;event.preventDefault();if(canSend.value)void send()}
function beginReply(row){if(sending.value)return;replyTo.value=row;nextTick(()=>composerInput.value?.focus())}
function pasteAttachment(event){
  if(!detail.value||detail.value.can_post===false||!attachmentsEnabled.value||pendingFile.value||sending.value||recorder.recording.value||recorder.requesting.value)return
  const file=clipboardImage(event.clipboardData)
  if(!file)return
  event.preventDefault();setFile(file)
}


const replyTo=ref(null), mentionUsers=ref([]), reactionBusy=ref(false), preferenceBusy=ref(false)
const prefs=ref({pinned:false,muted:false,follow_up:false,follow_up_supported:false})
const creating=ref(false),membersOpen=ref(false),agents=ref([]),agentQuery=ref(''),chosen=ref([]),createKind=ref('DM'),groupTitle=ref('')
const dialogError=ref(''),dialogBusy=ref(false)
const searchOpen=ref(false),searchQuery=ref(''),searchRows=ref([]),searchNext=ref(null),searchBusy=ref(false),searchError=ref(''),searched=ref(false)
let searchGeneration=0, lastSearch=''
function clearSearch(){++searchGeneration;searchRows.value=[];searchNext.value=null;searchBusy.value=false;searchError.value='';searched.value=false;lastSearch=''}
function openSearch(){clearSearch();searchQuery.value='';searchOpen.value=true}
function toggleConversationSearch(){if(searchOpen.value)searchOpen.value=false;else openSearch()}
function conversationSearchKey(event){if(!detail.value||!selected.value||creating.value||membersOpen.value||expansionOpen.value||channelsOpen.value||quickReplyOpen.value||!isConversationSearchShortcut(event))return;event.preventDefault();if(!searchOpen.value)openSearch()}
watch(searchQuery,clearSearch)
async function searchMessages(more=false){
  const query=searchQuery.value.trim(),thread=selected.value
  if(query.length<2||query.length>120||!thread||searchBusy.value||(more&&lastSearch!==query))return
  const g=++searchGeneration;searchBusy.value=true;searchError.value=''
  try{
    const r=await call('onechat.collaboration.search.messages',{thread,query,...(more?{before:searchNext.value}:{})})
    if(g!==searchGeneration||thread!==selected.value||!searchOpen.value)return
    searchRows.value=more?[...searchRows.value,...r.rows]:r.rows;searchNext.value=r.next;searched.value=true;lastSearch=query
  }catch(e){if(g===searchGeneration){clearSearch();searchError.value=errorMessage(e)}}
  finally{if(g===searchGeneration)searchBusy.value=false}
}
async function jumpToMessage(name){searchOpen.value=false;await nextTick();scroller.value?.querySelector('[data-activity="'+name+'"]')?.scrollIntoView({block:'center',behavior:'smooth'})}
watch(searchOpen,v=>{if(!v)clearSearch()})

const expansionOpen=ref(false),expansionUsers=ref([]),expansionQuery=ref(''),expansionTitle=ref(''),expansionChoices=ref([]),expansionChecked=ref(false),expansionBusy=ref(false),expansionError=ref('')
let expansionGeneration=0,expansionAttempt=null
const expansionAgents=computed(()=>agents.value.filter(a=>!a.self&&!detail.value?.members.some(m=>m.user===a.user)&&[a.name,a.extension].some(v=>String(v||'').toLowerCase().includes(expansionQuery.value.trim().toLowerCase()))))
function showExpansion(){membersOpen.value=false;expansionUsers.value=[];expansionQuery.value='';expansionTitle.value='';expansionChoices.value=[];expansionChecked.value=false;expansionError.value='';expansionAttempt=null;expansionOpen.value=true}
function toggleExpansion(user){expansionUsers.value=expansionUsers.value.includes(user)?expansionUsers.value.filter(u=>u!==user):[...expansionUsers.value,user].slice(0,30);expansionChecked.value=false;expansionChoices.value=[];expansionAttempt=null}
async function findExpansion(){
  if(expansionBusy.value||!expansionUsers.value.length)return
  const thread=selected.value,g=++expansionGeneration;expansionBusy.value=true;expansionError.value=''
  try{const r=await call('onechat.collaboration.group_expansion.candidates',{thread,added:expansionUsers.value});if(g===expansionGeneration&&thread===selected.value&&expansionOpen.value){expansionChoices.value=r.rows;expansionChecked.value=true}}
  catch(e){if(g===expansionGeneration)expansionError.value=errorMessage(e)}finally{if(g===expansionGeneration)expansionBusy.value=false}
}
async function expandConversation(existing){
  if(expansionBusy.value||!expansionChecked.value)return
  const thread=selected.value,g=++expansionGeneration,request={thread,added:[...expansionUsers.value].sort(),title:expansionTitle.value.trim(),existing}
  const fingerprint=JSON.stringify(request)
  if(!expansionAttempt||expansionAttempt.fingerprint!==fingerprint)expansionAttempt={fingerprint,nonce:nonce()}
  expansionBusy.value=true;expansionError.value=''
  try{const row=await call('onechat.collaboration.group_expansion.expand',{...request,nonce:expansionAttempt.nonce});if(g===expansionGeneration&&thread===selected.value&&expansionOpen.value){expansionOpen.value=false;await router.push({name:'InternalConversations',params:{thread:row.name},query:route.query});loadInternal(inbox)}}
  catch(e){if(g===expansionGeneration)expansionError.value=errorMessage(e)}finally{if(g===expansionGeneration)expansionBusy.value=false}
}
watch(expansionOpen,v=>{if(!v){++expansionGeneration;expansionBusy.value=false;expansionChoices.value=[]}})
const publicChannels=ref(false),channelsOpen=ref(false),channelQuery=ref(''),channelRows=ref([]),channelNext=ref(null),channelBusy=ref(false),channelError=ref('')
const restrictedChannels=ref(false),roleChannels=ref(false),departmentChannels=ref(false),channelTeam=ref(''),channelTeams=ref([]),policyBusy=ref(false)
const policyKinds={Restricted:'Team restricted',Role:'Role restricted',Department:'Department restricted'}
const policyLabels={'Team restricted':'Eligible team','Role restricted':'Eligible role','Department restricted':'Eligible department'}
const policyArgs={Restricted:'team',Role:'role',Department:'department'}
const policyKind=computed(()=>policyKinds[createKind.value]||null)
const directoryKind=computed(()=>createKind.value==='Public'||!!policyKind.value)
const teamOptions=computed(()=>[{label:__('Select restriction'),value:''},...channelTeams.value.map(t=>({label:t.title,value:t.name}))])
let policyGeneration=0
function membershipEventLabel(row){
  const a=row.membership_audit
  if(!a)return __(row.kind)
  const reasons={created:'Initial membership',invited:'Member invited',self_join:'Member joined',removed:'Member removed',left:'Member left',offboard:'Employee offboarded',team_removed:'Team access revoked',policy_revoked:'Eligibility revoked',dm_reopened:'Direct conversation reopened',role_changed:'Role changed',ownership_transfer:'Ownership transferred',ownership_recovery:'Ownership recovered'}
  return [__(reasons[a.reason]||row.kind),a.target,row.author].filter(Boolean).join(' · ')
}
function channelKindLabel(kind){return ({'Team restricted':'Team channel','Role restricted':'Role channel','Department restricted':'Department channel',Public:'Public channel',Private:'Private channel'})[kind]||'Private channel'}
const channelVisibilityFilter=ref(''),channelJoinedOnly=ref(false)
const channelFilters=computed(()=>[{label:__('All discoverable channels'),value:''},{label:__('Public'),value:'Public'},...(restrictedChannels.value?[{label:__('Team restricted'),value:'Team restricted'}]:[]),...(roleChannels.value?[{label:__('Role restricted'),value:'Role restricted'}]:[]),...(departmentChannels.value?[{label:__('Department restricted'),value:'Department restricted'}]:[])])
let channelGeneration=0
const kindOptions=computed(()=>[{label:__('Direct message'),value:'DM'},{label:__('Private group'),value:'Group'},{label:__('Private channel'),value:'Channel'},...(publicChannels.value?[{label:__('Public channel'),value:'Public'}]:[]),...(restrictedChannels.value?[{label:__('Team-restricted channel'),value:'Restricted'}]:[]),...(roleChannels.value?[{label:__('Role-restricted channel'),value:'Role'}]:[]),...(departmentChannels.value?[{label:__('Department-restricted channel'),value:'Department'}]:[])])
function resetChannels(){++channelGeneration;channelRows.value=[];channelNext.value=null;channelBusy.value=false;channelError.value=''}
watch(channelQuery,resetChannels,{flush:'sync'})
watch([channelVisibilityFilter,channelJoinedOnly],()=>{resetChannels();if(channelsOpen.value)void findChannels()},{flush:'sync'})
watch(channelsOpen,v=>{if(!v)resetChannels()})
function openChannels(){channelQuery.value='';resetChannels();channelsOpen.value=true;void findChannels()}
async function findChannels(more=false){
  if(!publicChannels.value||channelBusy.value)return
  const g=++channelGeneration;channelBusy.value=true;channelError.value=''
  try{const r=await call('onechat.collaboration.channels.discover',{query:channelQuery.value.trim(),visibility:channelVisibilityFilter.value||null,joined_only:channelJoinedOnly.value?1:0,...(more?{after:channelNext.value}:{})})
    if(g!==channelGeneration||!channelsOpen.value)return
    channelRows.value=more?[...channelRows.value,...r.rows]:r.rows;channelNext.value=r.next
  }catch(e){if(g===channelGeneration)channelError.value=errorMessage(e)}finally{if(g===channelGeneration)channelBusy.value=false}
}
async function joinChannel(channel){
  if(channelBusy.value)return
  const g=++channelGeneration;channelBusy.value=true;channelError.value=''
  try{const row=channel.joined?channel:await call('onechat.collaboration.channels.join',{thread:channel.name})
    if(g!==channelGeneration||!channelsOpen.value||!alive)return
    channelsOpen.value=false;await router.push({name:'InternalConversations',params:{thread:row.name},query:route.query});void loadInternal(inbox)
  }catch(e){if(g===channelGeneration)channelError.value=errorMessage(e)}finally{if(g===channelGeneration)channelBusy.value=false}
}
const mentionOptions=computed(()=>(detail.value?.members||[]).filter(m=>!m.self).map(m=>({label:'@'+m.name, onClick:()=>toggleMention(m)})))
const syncOpen=ref(false),syncState=ref(null)
const syncEventLabels={'Sync requested':'Requested WhatsApp sync','Sync consented':'Agreed to WhatsApp sync — delivery pending','Sync disabled':'Turned off WhatsApp sync'}
function syncChanged(value){if(value&&(!syncState.value||value.revision>=syncState.value.revision))syncState.value=value;void loadThread()}
const actionNotice=ref(''),unreadBusy=ref(false)
const preferenceOptions=computed(()=>[{label:__('Mark unread'),icon:'lucide-mail',onClick:markUnread},{label:__('Copy conversation link'),icon:'lucide-link',onClick:copyConversationLink},...(syncState.value?[{label:__('WhatsApp synchronization'),icon:'lucide-smartphone',onClick:()=>{syncOpen.value=!syncOpen.value}}]:[]),...(prefs.value.follow_up_supported?[{label:prefs.value.follow_up?__('Clear personal follow-up'):__('Flag for personal follow-up'),icon:'lucide-flag',onClick:()=>setPreference('follow_up')}]:[]),{label:prefs.value.pinned?__('Unpin'):__('Pin conversation'),icon:'lucide-pin',onClick:()=>setPreference('pinned')},{label:prefs.value.muted?__('Unmute'):__('Mute conversation'),icon:'lucide-bell-off',onClick:()=>setPreference('muted')}])
const reactionLabels={like:'👍',heart:'❤️',laugh:'😄',celebrate:'🎉',acknowledge:'✅'}
function reactionLabel(key){return reactionLabels[key]||key}
function reactionOptions(row){return Object.keys(reactionLabels).map(key=>({label:reactionLabel(key),onClick:()=>react(row,key,!row.reactions?.some(r=>r.reaction===key&&r.mine))}))}
function toggleMention(person){if(sending.value)return;mentionUsers.value=mentionUsers.value.some(m=>m.user===person.user)?mentionUsers.value.filter(m=>m.user!==person.user):[...mentionUsers.value,person]}
async function react(row,reaction,enabled){if(reactionBusy.value||!detail.value)return;const g=generation;reactionBusy.value=true;try{await rpc('set_reaction',{thread:selected.value,name:row.name,reaction,enabled:enabled?1:0});if(g===generation)await loadThread()}catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{reactionBusy.value=false}}
async function setPreference(field){if(preferenceBusy.value||!detail.value)return;const g=generation;preferenceBusy.value=true;try{const r=await rpc('set_preference',{thread:selected.value,field,enabled:prefs.value[field]?0:1});if(g===generation){prefs.value={...prefs.value,...r};if(field==='follow_up'){actionNotice.value=r.follow_up?__('Added to your Follow-ups. Only you can see this flag.'):__('Personal follow-up cleared.');void refreshInternalCounts()}await loadInternal(inbox)}}catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{preferenceBusy.value=false}}
const availableAgents=computed(()=>agents.value.filter(a=>!a.self&&[a.name,a.extension].some(v=>String(v||'').toLowerCase().includes(agentQuery.value.trim().toLowerCase()))))
const isOwner=computed(()=>detail.value?.kind!=='DM'&&detail.value?.members.some(m=>m.self&&m.role==='Owner'))
const canManage=computed(()=>detail.value?.kind!=='DM'&&detail.value?.members.some(m=>m.self&&['Owner','Moderator'].includes(m.role)))
function roleOptions(member){return [
  {label:member.role==='Moderator'?__('Make member'):__('Make moderator'),icon:'lucide-shield',onClick:()=>govern('set_role',{user:member.user,role:member.role==='Moderator'?'Member':'Moderator'},__('Change member role?'))},
  {label:__('Transfer ownership'),icon:'lucide-user-cog',onClick:()=>govern('transfer_ownership',{user:member.user},__('Transfer ownership?'))}
]}
function leaveConversation(){govern('leave',{},__('Leave this conversation?'))}
function govern(method,args,title){
  const thread=selected.value
  ui.confirm({title,message:method==='leave'?__('You will lose access to this private conversation.'):__('This changes who can manage this conversation.'),action:__('Confirm'),onConfirm:async()=>{
    if(thread!==selected.value||dialogBusy.value)return
    dialogBusy.value=true;dialogError.value=''
    try{await call('onechat.collaboration.governance.'+method,{thread,...args})
      if(method==='leave'){membersOpen.value=false;await router.replace({name:'Inbox',query:route.query})}
      else await loadThread()
      await loadInternal(inbox)
    }catch(e){dialogError.value=errorMessage(e)}finally{dialogBusy.value=false}
  }})
}

let threadRequest=null,lastThreadOk=0
let alive=true, timer, socket, generation=0, joined=null, sendAttempt=null, createAttempt=null, marked=0
const rpc=(method,args={})=>call('onechat.collaboration.api.'+method,args)
function atBottom(){return !scroller.value||scroller.value.scrollHeight-scroller.value.scrollTop-scroller.value.clientHeight<100}
let readRequest=null
async function markRead(){
  const thread=selected.value, seq=timeline.value.at(-1)?.sequence||0
  if(readRequest||unreadBusy.value||!alive||!detail.value||document.visibilityState!=='visible'||!atBottom()||seq<=marked)return
  const g=generation;invalidateInternalAlerts();readRequest=rpc('mark_read',{thread,sequence:seq})
  try {await readRequest;invalidateInternalAlerts();if(g===generation&&thread===selected.value){marked=Math.max(marked,seq);loadInternal(inbox);refreshInternalCounts()}}catch{}finally{readRequest=null}
}
async function markUnread(){
  if(unreadBusy.value||!detail.value||sending.value||recorder.recording.value||recorder.requesting.value)return
  if(draft.value.trim()||pendingFile.value){actionNotice.value=__('Send or clear your draft before marking unread.');return}
  const thread=selected.value,g=generation
  unreadBusy.value=true;actionNotice.value=''
  try{
    if(readRequest)await readRequest.catch(()=>{})
    if(!alive||g!==generation||thread!==selected.value)return
    const result=await rpc('mark_unread',{thread})
    if(g!==generation||thread!==selected.value)return
    if(!result.unread){actionNotice.value=__('No incoming messages or calls to mark unread.');return}
    if(draft.value.trim()||pendingFile.value||sending.value||recorder.recording.value||recorder.requesting.value){marked=Math.max(marked,timeline.value.at(-1)?.sequence||0);actionNotice.value=__('Marked unread. Your draft is preserved.');void loadInternal(inbox);void refreshInternalCounts();return}
    await router.replace({name:'Inbox',query:route.query})
    void loadInternal(inbox);void refreshInternalCounts()
  }catch(e){if(g===generation)threadError.value=errorMessage(e)}finally{unreadBusy.value=false}
}
async function copyConversationLink(){
  if(!detail.value||!selected.value)return
  const g=generation
  try{
    const href=router.resolve({name:'InternalConversations',params:{thread:selected.value}}).href
    await navigator.clipboard.writeText(new URL(href,window.location.origin).href)
    if(g===generation)actionNotice.value=__('Conversation link copied. Only authorized members can open it.')
  }catch(e){if(g===generation)threadError.value=__('Could not copy the conversation link.')}
}
function onScroll(){if(atBottom())markRead()}
async function loadThread(more=false){
  const thread=selected.value,g= generation
  if(!thread||threadRequest===g||!enabled.value||!alive)return
  threadRequest=g
  if(more||!detail.value)threadBusy.value=true
  const bottom=atBottom(),oldHeight=scroller.value?.scrollHeight||0,oldTop=scroller.value?.scrollTop||0
  try{
    const r=await rpc('timeline',{thread,...(more&&threadNext.value?{before:threadNext.value}:{})})
    if(!alive||g!==generation)return
    const changed=joined!==r.joined_seq
    if(changed){timeline.value=[];threadNext.value=null;marked=r.read_seq||0}
    joined=r.joined_seq
    lastThreadOk=Date.now()
    if(changed||!syncState.value||!r.sync||r.sync.revision>=syncState.value.revision){if(!sameSnapshot(syncState.value,r.sync||null))syncState.value=r.sync||null}
    if(!sameSnapshot(detail.value,r.thread))detail.value=r.thread
    const nextPrefs={pinned:!!r.pinned,muted:!!r.muted,follow_up:!!r.follow_up,follow_up_supported:!!r.follow_up_supported};if(!sameSnapshot(prefs.value,nextPrefs))prefs.value=nextPrefs
    if(changed){replyTo.value=null;mentionUsers.value=[];searchOpen.value=false;clearSearch();clearFile();recorder.cancel();composerError.value=''}
    const oldest=timeline.value[0]?.sequence
    timeline.value=reconcileRows(timeline.value,mergeActivity(timeline.value,r.rows,joined))
    if(more||changed||!oldest||oldest>= (r.rows[0]?.sequence||0))threadNext.value=r.next
    threadError.value=''
    await nextTick()
    if(g!==generation)return
    if(more&&scroller.value)scroller.value.scrollTop=oldTop+scroller.value.scrollHeight-oldHeight
    else if(bottom&&scroller.value)scroller.value.scrollTop=scroller.value.scrollHeight
    if(!more)markRead()
  }catch(e){if(alive&&g===generation&&(accessFailure(e)||!detail.value||Date.now()-lastThreadOk>60000)){syncOpen.value=false;syncState.value=null;detail.value=null;timeline.value=[];threadNext.value=null;draft.value='';searchOpen.value=false;clearSearch();clearFile();recorder.cancel();threadError.value=errorMessage(e)}}
  finally{if(threadRequest===g)threadRequest=null;if(g===generation)threadBusy.value=false}
}
function refresh(){if(document.visibilityState==='visible')loadThread()}
// Membership revocation is not an ordinary new-message refresh. Clear all
// private state synchronously and invalidate outstanding timeline/search/media
// requests; only a fresh authorized timeline may populate it again.
function revokeAccess(){
  quickReplyOpen.value=false;actionNotice.value='';
  ++generation;++expansionGeneration;++policyGeneration;creating.value=false;policyBusy.value=false;channelTeam.value='';channelTeams.value=[];channelsOpen.value=false;resetChannels()
  syncOpen.value=false;syncState.value=null;detail.value=null;timeline.value=[];threadNext.value=null;joined=null;marked=0
  threadBusy.value=false;sending.value=false;sendAttempt=null;draft.value='';composerError.value=''
  replyTo.value=null;mentionUsers.value=[];membersOpen.value=false
  expansionOpen.value=false;expansionChoices.value=[];expansionAttempt=null
  searchOpen.value=false;clearSearch();clearFile();recorder.cancel()
  void loadThread()
}
async function send(){
  const thread=selected.value, body=draft.value.trim(),g=generation,file=pendingFile.value
  if((!body&&!file)||!detail.value||detail.value.can_post===false||sending.value||recorder.recording.value||recorder.requesting.value)return
  const request={thread,body,reply_to:replyTo.value?.name||null,mentions:mentionUsers.value.map(m=>m.user).sort()}
  const fingerprint=JSON.stringify({...request,voice:isVoiceNote.value})
  if(!sendAttempt||sendAttempt.fingerprint!==fingerprint||sendAttempt.file!==file)sendAttempt={fingerprint,file,request:{...request,nonce:nonce()}}
  const attempt=sendAttempt
  sending.value=true;composerError.value=''
  try{
    if(file){
      const encoded=await encodeAttachment(file)
      if(!alive||g!==generation)return
      const {body,...base}=attempt.request
      await call('onechat.collaboration.media.send',{...base,filename:file.name,encoded,caption:body,voice_note:isVoiceNote.value?1:0})
    }else await rpc('send_message',attempt.request)
    if(!alive||g!==generation)return
    if(draft.value.trim()===body){draft.value='';replyTo.value=null;mentionUsers.value=[]}
    clearFile();sendAttempt=null;await loadThread();await loadInternal(inbox)
  }catch(e){if(g===generation)composerError.value=errorMessage(e)}
  finally{if(g===generation){sending.value=false;await nextTick();if(g===generation&&window.matchMedia('(pointer: fine)').matches)composerInput.value?.focus()}}
}
async function directory(){
  try{const r=await call('onechat.calling.extensions.directory');if(alive)agents.value=r.rows||[]}
  catch(e){dialogError.value=errorMessage(e)}
}
function showCreate(){
  const kind=internalInbox.newDialog?internalInbox.newKind:'DM'
  internalInbox.newDialog=0;creating.value=true;createKind.value=kind;chosen.value=[];groupTitle.value='';agentQuery.value='';dialogError.value='';createAttempt=null;directory()
}
function selectAgent(user){if(createKind.value==='DM')chosen.value=[user];else if(chosen.value.includes(user))chosen.value=chosen.value.filter(u=>u!==user);else if(chosen.value.length<31)chosen.value=[...chosen.value,user]}
watch(createKind,async kind=>{
  const request=++policyGeneration
  chosen.value=[];createAttempt=null;channelTeam.value='';channelTeams.value=[];policyBusy.value=false
  if(!policyKinds[kind])return
  const g=generation;policyBusy.value=true
  try{const r=await call('onechat.collaboration.channels.eligible_targets',{kind:policyKinds[kind]})
    if(alive&&g===generation&&request===policyGeneration&&creating.value&&createKind.value===kind)channelTeams.value=r.rows||[]
  }catch(e){if(g===generation&&request===policyGeneration)dialogError.value=errorMessage(e)}
  finally{if(request===policyGeneration)policyBusy.value=false}
})
watch(creating,v=>{if(!v){++policyGeneration;policyBusy.value=false;channelTeam.value='';channelTeams.value=[]}})
async function createConversation(){
  if(dialogBusy.value||(!directoryKind.value&&!chosen.value.length)||(policyKind.value&&(!channelTeam.value||policyBusy.value)))return
  const g=generation
  dialogBusy.value=true;dialogError.value=''
  try{
    let row
    if(createKind.value==='DM')row=await rpc('open_dm',{user:chosen.value[0]})
    else{
      const request={participants:[...chosen.value].sort(),title:groupTitle.value.trim(),kind:createKind.value}
      const fingerprint=JSON.stringify({...request,team:channelTeam.value})
      if(!createAttempt||createAttempt.fingerprint!==fingerprint)createAttempt={fingerprint,nonce:nonce()}
      row=directoryKind.value?await call('onechat.collaboration.channels.create',{title:request.title,nonce:createAttempt.nonce,...(policyKind.value?{[policyArgs[createKind.value]]:channelTeam.value}:{})}):await rpc('create_group',{...request,nonce:createAttempt.nonce})
    }
    if(!alive||g!==generation)return
    creating.value=false;await router.push({name:'InternalConversations',params:{thread:row.name},query:route.query});loadInternal(inbox)
  }catch(e){dialogError.value=errorMessage(e)}finally{dialogBusy.value=false}
}
function showMembers(){membersOpen.value=true;agentQuery.value='';dialogError.value='';directory()}
function changeMember(user,adding){
  const thread=selected.value
  ui.confirm({title:adding?__('Add member?'):__('Remove member?'),message:adding?__('This person will gain access to new conversation activity.'):__('This person will lose access to the conversation.'),action:adding?__('Add'):__('Remove'),onConfirm:async()=>{
    if(thread!==selected.value||dialogBusy.value)return
    dialogBusy.value=true;dialogError.value=''
    try{await rpc(adding?'add_member':'remove_member',{thread,user});await loadThread();await loadInternal(inbox)}
    catch(e){dialogError.value=errorMessage(e)}finally{dialogBusy.value=false}
  }})
}
watch(selected,()=>{++generation;actionNotice.value='';quickReplyOpen.value=false;syncOpen.value=false;syncState.value=null;expansionOpen.value=false;searchOpen.value=false;clearSearch();clearFile();recorder.cancel();replyTo.value=null;mentionUsers.value=[];prefs.value={pinned:false,muted:false,follow_up:false,follow_up_supported:false};detail.value=null;timeline.value=[];threadNext.value=null;threadError.value='';composerError.value='';draft.value='';joined=null;marked=0;threadBusy.value=false;sending.value=false;sendAttempt=null;membersOpen.value=false;loadThread()})
watch(()=>internalInbox.newDialog,v=>{if(v&&enabled.value)showCreate()})
onMounted(async()=>{
  document.addEventListener('keydown',conversationSearchKey)
  startInbox();setActive(null)
  try{const r=await rpc('status');if(!alive)return;enabled.value=r.enabled;attachmentsEnabled.value=!!r.attachments;publicChannels.value=!!r.public_channels;restrictedChannels.value=!!r.restricted_channels;roleChannels.value=!!r.role_channels;departmentChannels.value=!!r.department_channels;if(enabled.value){if(internalInbox.newDialog)showCreate();if(!alive)return;loadThread();socket=useSocket();socket.on('onechat_internal_activity',refresh);socket.on('onechat_internal_access_changed',revokeAccess);socket.on('connect',refresh);timer=setInterval(refresh,10000);document.addEventListener('visibilitychange',refresh)}}
  catch(e){error.value=errorMessage(e)}finally{checking.value=false}
})
onBeforeUnmount(()=>{alive=false;++generation;++channelGeneration;++policyGeneration;clearFile();recorder.cancel();clearInterval(timer);socket?.off('onechat_internal_activity',refresh);socket?.off('onechat_internal_access_changed',revokeAccess);socket?.off('connect',refresh);document.removeEventListener('visibilitychange',refresh);document.removeEventListener('keydown',conversationSearchKey)})
</script>
