import {ref,computed} from 'vue'
import {call} from 'frappe-ui'

const rows=ref([]),stale=ref(false),ending=ref(false)
let last=0
const active=computed(()=>rows.value[0]||null)
function acceptSnapshot(value){
  rows.value=Array.isArray(value)?value.filter(row=>row?.name&&['Connected','Unconfirmed','Ending'].includes(row.status)).slice(0,2):[]
  last=Date.now();stale.value=false
}
function unavailable(){
  if(rows.value.length&&Date.now()-last>12000)stale.value=true
}
async function end(name){
  if(ending.value||!active.value||active.value.name!==name)return false
  ending.value=true
  try{
    const result=await call('onechat.calling.mobile_controls.end',{name,confirm:'END'})
    if(result?.status==='Ending'&&active.value?.name===name){
      rows.value=rows.value.map(row=>row.name===name?{...row,status:'Ending'}:row)
      return true
    }
    return false
  }finally{ending.value=false}
}
export function useHandsetCall(){return {active,stale,ending,acceptSnapshot,unavailable,end}}
