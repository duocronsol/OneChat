import { ref,watch } from 'vue'
import { useVoiceCall } from './useVoiceCall'
import { useOutboundCall } from './useOutboundCall'
import { createMixedCall } from '../utils/mixedCall.js'
let instance
export function useMixedCall(){
 if(!instance){
  const inbound=useVoiceCall(),outbound=useOutboundCall()
  instance=createMixedCall({ref,inbound,outbound})
  watch([inbound.active,outbound.active],([a,b])=>{if(!a&&!b)instance.error.value=''})
 }
 return instance
}
