<template>
  <ResponsiveDialog v-model:open="open" :title="__('Dial pad')" size="sm">
    <div class="flex flex-col gap-4">
      <div class="flex items-center justify-between gap-2">
        <span class="text-sm text-ink-gray-6">{{ __('Your extension') }}</span>
        <Badge v-if="ownExtension">{{ ownExtension }}</Badge>
        <Button variant="ghost" icon="lucide-refresh-cw" :label="__('Refresh directory')" :loading="loading" @click="load" />
      </div>
      <ErrorMessage :message="error" />
      <div class="flex items-center gap-2">
        <input :value="number" inputmode="numeric" autocomplete="off" :aria-label="__('Extension number')"
          :placeholder="__('Extension')" class="min-w-0 flex-1 rounded-6 border border-outline-gray-2 bg-surface-base px-3 py-3 text-center text-2xl tabular-nums text-ink-gray-9"
          @input="number = normalizeExtension($event.target.value); $event.target.value = number" />
        <Button variant="ghost" icon="lucide-delete" :label="__('Delete last digit')" :disabled="!number" @click="number = number.slice(0, -1)" />
      </div>
      <div class="grid grid-cols-3 gap-2">
        <Button v-for="digit in digits" :key="digit" size="xl" variant="subtle" class="!h-12 !text-xl tabular-nums"
          :label="digit" :disabled="number.length >= 4" @click="number = normalizeExtension(number + digit)" />
        <Button variant="ghost" :label="__('Clear')" :disabled="!number" @click="number = ''" />
        <Button size="xl" variant="subtle" class="!h-12 !text-xl tabular-nums" label="0"
          :disabled="number.length >= 4" @click="number = normalizeExtension(number + '0')" />
        <Button variant="ghost" icon="lucide-delete" :label="__('Backspace')" :disabled="!number" @click="number = number.slice(0, -1)" />
      </div>
      <div v-if="target" class="flex items-center gap-3 rounded-6 border border-outline-gray-2 p-3">
        <Avatar :label="target.name" size="md" />
        <div class="min-w-0 flex-1">
          <p class="truncate text-sm font-medium">{{ target.name }} <span v-if="target.self">({{ __('You') }})</span></p>
          <p class="text-xs text-ink-gray-5">{{ __(target.availability || 'Unknown') }}</p>
        </div>
        <Badge>{{ target.extension }}</Badge>
      </div>
      <p v-else-if="number.length === 4 && !loading && !error" class="text-sm text-ink-gray-5">{{ __('No matching extension') }}</p>
      <div v-else-if="matches.length" class="max-h-36 overflow-auto">
        <button v-for="row in matches" :key="row.user" type="button"
          class="flex w-full items-center justify-between gap-2 rounded-4 p-2 text-left text-sm hover:bg-surface-gray-2"
          @click="number = String(row.extension)">
          <span class="truncate">{{ row.name }}</span><span class="tabular-nums text-ink-gray-6">{{ row.extension }}</span>
        </button>
      </div>
      <div class="flex flex-col gap-2">
        <Button variant="solid" icon-left="lucide-phone" :label="__('Call')" disabled />
        <p class="text-center text-xs text-ink-gray-5">{{ __('Extension lookup is available. Internal calling is not enabled yet.') }}</p>
      </div>
      <Button v-if="collaborationReady && target && !target.self" variant="subtle" icon-left="lucide-message-circle" :label="__('Open conversation')" :loading="opening" @click="openConversation" />
      <Button variant="ghost" icon-left="lucide-users" :label="__('Open agent directory')" @click="openDirectory" />
    </div>
  </ResponsiveDialog>
</template>
<script setup>
import { computed, ref, watch } from 'vue'
import { useRouter } from 'vue-router'
import { Avatar, Badge, Button, ErrorMessage, call } from 'frappe-ui'
import ResponsiveDialog from '@/components/Common/ResponsiveDialog.vue'
import { exactExtension, extensionMatches, normalizeExtension } from '@/utils/extensionDialer'
import { errorMessage } from '@/utils/format'
import { translate as __ } from '@/translation'

const open = defineModel('open', { type: Boolean, default: false })
const router = useRouter()
const digits = ['1','2','3','4','5','6','7','8','9']
const number = ref(''), rows = ref([]), loading = ref(false), error = ref('')
const collaborationReady = ref(false), opening = ref(false)
const ownExtension = computed(() => rows.value.find(row => row.self)?.extension)
const matches = computed(() => extensionMatches(rows.value, number.value))
const target = computed(() => exactExtension(rows.value, number.value))
let generation = 0
async function load() {
  const request = ++generation
  loading.value = true
  error.value = ''
  rows.value = []
  try {
    const result = await call('onechat.calling.extensions.directory')
    if (request === generation && open.value) rows.value = result.rows || []
    try {
      const status = await call('onechat.collaboration.api.status')
      if (request === generation && open.value) collaborationReady.value = !!status.enabled
    } catch { collaborationReady.value = false }
  } catch (err) {
    if (request === generation && open.value) error.value = errorMessage(err)
  } finally {
    if (request === generation) loading.value = false
  }
}
async function openConversation() {
  if (opening.value || !target.value || target.value.self) return
  const request = generation
  opening.value = true
  try {
    const row = await call('onechat.collaboration.api.open_dm', {user:target.value.user})
    if (request !== generation || !open.value) return
    open.value = false
    router.push({name:'InternalConversations',params:{thread:row.name}})
  } catch (err) { if (request === generation) error.value = errorMessage(err) }
  finally { opening.value = false }
}
function openDirectory() {
  open.value = false
  router.push({ name: 'VoiceCalls' })
}
watch(open, value => {
  number.value = ''
  rows.value = []
  error.value = ''
  collaborationReady.value = false
  if (value) load()
  else { ++generation; loading.value = false }
})
</script>
