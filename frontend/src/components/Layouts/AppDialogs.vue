<template>
  <Settings v-model:open="ui.settingsDialog" />
  <ConfirmDialog />
  <ExtensionDialer v-if="!embedded && session.user.name !== 'Guest'" v-model:open="ui.dialerDialog" />
  <InternalCallPanel v-if="!embedded && session.user.name !== 'Guest'" />
  <SearchPalette v-model:open="ui.searchDialog" />
</template>

<script setup>
import InternalCallPanel from '@/components/Common/InternalCallPanel.vue'
import ExtensionDialer from '@/components/Common/ExtensionDialer.vue'
import { embedded } from '@/data/embed'
import { session } from '@/data/session'
import Settings from '@/components/Settings/Settings.vue'
import ConfirmDialog from '@/components/Common/ConfirmDialog.vue'
import SearchPalette from '@/components/Search/SearchPalette.vue'
import { useUI } from '@/stores/ui'

const ui = useUI()
</script>
