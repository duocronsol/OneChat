import {ref,onBeforeUnmount} from 'vue'
import {MAX_ATTACHMENT_BYTES,RECORDING_LIMIT_SECONDS,recordingType,recordingExtension} from '@/utils/internalAttachment'
export function useInternalRecorder(onFile,onError){
  const recording=ref(false),requesting=ref(false),seconds=ref(0)
  let stream,recorder,timer,generation=0
  function release(){
    clearInterval(timer);timer=null
    stream?.getTracks().forEach(track=>track.stop());stream=null
    recording.value=false;requesting.value=false
  }
  function cancel(){
    ++generation
    if(recorder&&recorder.state!=='inactive'){recorder.ondataavailable=null;recorder.onstop=null;recorder.stop()}
    recorder=null;release();seconds.value=0
  }
  function stop(){if(recorder?.state==='recording')recorder.stop();clearInterval(timer)}
  async function start(){
    if(recording.value||requesting.value)return
    const g=++generation
    requesting.value=true
    try{
      const type=window.MediaRecorder&&recordingType(MediaRecorder)
      if(!type||!navigator.mediaDevices?.getUserMedia)throw new Error('Voice recording is not supported in this browser.')
      const audio=await navigator.mediaDevices.getUserMedia({audio:true,video:false})
      if(g!==generation){audio.getTracks().forEach(t=>t.stop());return}
      stream=audio;recorder=new MediaRecorder(audio,{mimeType:type,audioBitsPerSecond:32000})
      let chunks=[],size=0,tooLarge=false
      recorder.ondataavailable=e=>{
        if(g!==generation||!e.data.size)return
        size+=e.data.size
        if(size>MAX_ATTACHMENT_BYTES){tooLarge=true;stop();return}
        chunks.push(e.data)
      }
      recorder.onstop=()=>{
        if(g!==generation)return
        const mime=recorder.mimeType||type;release();recorder=null
        const ext=recordingExtension(mime)
        if(tooLarge||!ext||!size){onError(new Error('Recording is empty or too large.'));return}
        onFile(new File(chunks,'voice-message.'+ext,{type:mime}))
      }
      recorder.onerror=()=>{if(g===generation){cancel();onError(new Error('Could not record audio.'))}}
      recorder.start(250)
      recording.value=true;requesting.value=false;seconds.value=0
      timer=setInterval(()=>{seconds.value++;if(seconds.value>=RECORDING_LIMIT_SECONDS)stop()},1000)
    }catch(e){if(g===generation){cancel();onError(e)}}
  }
  onBeforeUnmount(cancel)
  return {recording,requesting,seconds,start,stop,cancel}
}
