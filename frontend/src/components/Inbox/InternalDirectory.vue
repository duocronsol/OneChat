<template>
  <section class="flex flex-col gap-3 rounded-6 border border-outline-gray-2 p-4">
    <div class="flex flex-wrap items-center justify-between gap-2">
      <div>
        <h2 class="text-base font-medium text-ink-gray-9">{{ __('Internal extensions') }}</h2>
        <p class="text-sm text-ink-gray-5">{{ callingReady?__('Site-local agent directory and calling availability.'):__('Site-local agent directory. Internal calling is not ready for this account.') }}</p>
      </div>
      <Button variant="subtle" icon-left="lucide-refresh-cw" :loading="loading" :label="__('Refresh')" @click="load" />
    </div>
    <FormControl v-model="query" type="text" :placeholder="__('Search name or extension')" />
    <ErrorMessage :message="error" />
    <div v-if="!filtered.length && !loading" class="py-4 text-sm text-ink-gray-5">{{ __('No matching agents') }}</div>
    <div v-for="row in filtered" :key="row.user" class="flex flex-wrap items-center gap-3 border-t border-outline-gray-1 pt-3">
      <Avatar :label="row.name" size="md" />
      <div class="min-w-0 flex-1">
        <p class="truncate text-sm font-medium text-ink-gray-9">{{ row.name }} <span v-if="row.self" class="text-xs text-ink-gray-5">{{ __('(You)') }}</span></p>
        <p class="text-xs text-ink-gray-5">{{ __(presenceDetail(row)) }}</p>
      </div>
      <Badge :theme="callPresence(row) === 'Available' ? 'green' : 'gray'">{{ row.extension || __('Unassigned') }}</Badge>
      <template v-if="admin">
        <div v-if="editing === row.user" class="flex items-center gap-1">
          <FormControl v-model="number" type="text" :placeholder="__('2000–8999')" class="w-28" />
          <Button size="sm" :loading="saving" :label="__('Save')" @click="save(row)" />
          <Button size="sm" variant="ghost" :label="__('Cancel')" @click="editing=null" />
        </div>
        <Button v-else size="sm" variant="ghost" :label="__('Edit extension')" @click="edit(row)" />
        <Button v-if="externalReady&&row.extension" size="sm" :variant="row.external_dialable?'subtle':'outline'" :label="row.external_dialable?__('External IVR: on'):__('External IVR: off')" :aria-pressed="!!row.external_dialable" :disabled="saving" @click="toggleExternal(row)" />
      </template>
    </div>
  </section>
</template>
<script setup>
import { computed, onMounted, ref } from 'vue'
import { Avatar, Badge, Button, ErrorMessage, FormControl, call } from 'frappe-ui'
import { translate as __ } from '@/translation'
import { errorMessage } from '@/utils/format'
import {callPresence,presenceDetail} from '@/utils/callPresence'
const callingReady=ref(false),externalReady=ref(false)
const rows = ref([]), admin = ref(false), loading = ref(false), saving = ref(false), error = ref('')
const query = ref(''), editing = ref(null), number = ref('')
const filtered = computed(() => {
  const term = query.value.trim().toLowerCase()
  return rows.value.filter(r => [r.name,r.extension].some(v=>String(v||'').toLowerCase().includes(term)))
})
async function load() {
  if (loading.value) return
  loading.value=true;error.value=''
  try {
    const result=await call('onechat.calling.extensions.directory')
    rows.value=result.rows || [];admin.value=!!result.admin;callingReady.value=!!result.calling_ready;externalReady.value=!!result.external_dialable_supported
  } catch(e) {rows.value=[];admin.value=false;callingReady.value=false;externalReady.value=false;error.value=errorMessage(e)}
  finally {loading.value=false}
}
function edit(row) {editing.value=row.user;number.value=row.extension || ''}
async function save(row) {
  if (saving.value) return
  saving.value=true;error.value=''
  try {
    await call('onechat.calling.extensions.set_extension',{user:row.user,extension:number.value.trim()})
    editing.value=null;await load()
  } catch(e) {error.value=errorMessage(e)}
  finally {saving.value=false}
}
async function toggleExternal(row){
  if(saving.value||!admin.value||!externalReady.value)return
  saving.value=true;error.value=''
  try{await call('onechat.calling.extensions.set_external_dialable',{user:row.user,enabled:row.external_dialable?0:1});await load()}
  catch(e){error.value=errorMessage(e)}finally{saving.value=false}
}
onMounted(load)
</script>
