// A Frappe QueryDeadlockError means the request transaction must be retried
// with a fresh HTTP request, not by replaying arbitrary network failures.
// All allowed operations have stable nonce/device/phase/revision semantics.
const retryable=new Set(['start','incoming','action','ice_config','put_description','poll','set_hold'])
export function isCallConflict(error){
  return error?.exc_type==='QueryDeadlockError'
}
export async function retryCallRequest(request,method,args,{current=()=>true,wait=ms=>new Promise(resolve=>setTimeout(resolve,ms)),delays=[100,250,500]}={}){
  for(let attempt=0;;attempt++){
    if(!current())throw new Error('Call cancelled')
    try{return await request(method,args)}
    catch(error){
      if(!isCallConflict(error)||!retryable.has(method)||attempt>=delays.length||!current())throw error
      await wait(delays[attempt])
    }
  }
}
export function callError(error,fallback='Call connection failed. Please try again.'){
  if(isCallConflict(error))return 'The call is temporarily busy. Please try again.'
  // Frappe UI puts URL/exception details in message; do not expose them.
  const text=error?.messages?.find(m=>typeof m==='string'&&m.trim()&&m!=='Internal Server Error')
  if(text)return text
  const message=error?.message
  return typeof message==='string'&&!message.includes('/api/')&&!error?.exc_type?message:fallback
}
