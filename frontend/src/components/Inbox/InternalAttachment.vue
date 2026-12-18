<template>
  <div class="mt-2 flex flex-col gap-2 rounded-6 border border-outline-gray-2 p-2">
    <div class="flex items-center gap-2">
      <span :class="attachment.voice_note?'lucide-mic':attachment.mime.startsWith('image/')?'lucide-image':'lucide-file-text'" class="size-5 shrink-0 text-ink-gray-6"/>
      <div class="min-w-0 flex-1">
        <p class="break-all text-sm font-medium">{{ attachment.voice_note?__('Voice message'):attachment.filename }}</p>
        <p class="text-xs text-ink-gray-5">{{ sizeLabel }}</p>
      </div>
      <Button v-if="playable&&!url" size="sm" variant="ghost" :icon="attachment.mime.startsWith('image/')?'lucide-eye':'lucide-play'" :label="__('Load preview')" :loading="busy" @click="load(false)"/>
      <Button size="sm" variant="ghost" icon="lucide-download" :label="__('Download file')" :loading="busy" @click="load(true)"/>
    </div>
    <img v-if="url&&attachment.mime.startsWith('image/')" :src="url" :alt="attachment.filename" class="max-h-64 max-w-full rounded-4 object-contain"/>
    <audio v-if="url&&attachment.mime.startsWith('audio/')" :src="url" controls preload="metadata" class="max-w-full"/>
    <ErrorMessage :message="error"/>
  </div>
</template>
<script setup>
import {computed,onBeforeUnmount,ref,watch} from 'vue'
import {Button,ErrorMessage,call} from 'frappe-ui'
import {errorMessage} from '@/utils/format'
import {translate as __} from '@/translation'
const props=defineProps({thread:String,name:String,attachment:{type:Object,required:true}})
const url=ref(''),busy=ref(false),error=ref('')
let generation=0
const previewTypes=new Set(['image/png','image/jpeg','image/webp','audio/webm','audio/ogg','audio/wav','audio/mp4','audio/mpeg'])
const playable=computed(()=>previewTypes.has(props.attachment.mime))
const sizeLabel=computed(()=>props.attachment.size_bytes>=1048576?(props.attachment.size_bytes/1048576).toFixed(1)+' MiB':Math.ceil(props.attachment.size_bytes/1024)+' KiB')
function clear(){++generation;if(url.value)URL.revokeObjectURL(url.value);url.value='';busy.value=false;error.value=''}
async function load(download){
  if(busy.value||(!download&&!playable.value))return
  const g=generation;busy.value=true;error.value=''
  try{
    // Reauthorize on every explicit retrieval, including repeated downloads.
    const r=await call('onechat.collaboration.media.fetch',{thread:props.thread,name:props.name})
    if(g!==generation)return
    const bytes=Uint8Array.from(atob(r.payload),c=>c.charCodeAt(0))
    if(bytes.length!==r.size_bytes||r.mime!==props.attachment.mime)throw new Error('Attachment metadata mismatch')
    const blob=new Blob([bytes],{type:download?'application/octet-stream':r.mime})
    const next=URL.createObjectURL(blob)
    if(download){
      const a=document.createElement('a');a.href=next;a.download=r.filename;a.click();setTimeout(()=>URL.revokeObjectURL(next),1000)
    }else{
      if(url.value)URL.revokeObjectURL(url.value);url.value=next
    }
  }catch(e){if(g===generation){if(url.value)URL.revokeObjectURL(url.value);url.value='';error.value=errorMessage(e)}}
  finally{if(g===generation)busy.value=false}
}
watch(()=>[props.thread,props.name],clear)
onBeforeUnmount(clear)
</script>
