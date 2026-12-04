export const MAX_ATTACHMENT_BYTES=4*1024*1024
export const ATTACHMENT_ACCEPT='.pdf,.png,.jpg,.jpeg,.webp,.txt,.csv,.webm,.ogg,.wav,.m4a,.mp3'
export const RECORDING_LIMIT_SECONDS=60
export function recordingType(recorder){
  return ['audio/webm;codecs=opus','audio/ogg;codecs=opus','audio/mp4','audio/webm'].find(type=>recorder.isTypeSupported(type))||''
}
export function recordingExtension(type){
  if(type.startsWith('audio/webm'))return 'webm'
  if(type.startsWith('audio/ogg'))return 'ogg'
  if(type.startsWith('audio/mp4'))return 'm4a'
  return null
}
export function encodeAttachment(file){
  if(!file||!file.size||file.size>MAX_ATTACHMENT_BYTES)return Promise.reject(new Error('Choose a file up to 4 MiB.'))
  return new Promise((resolve,reject)=>{
    const reader=new FileReader()
    reader.onerror=()=>reject(new Error('Could not read attachment.'))
    reader.onload=()=>resolve(String(reader.result).split(',',2)[1])
    reader.readAsDataURL(file)
  })
}
