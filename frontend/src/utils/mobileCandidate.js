// Keep browser audio gated until a confirmed, promoted winner is returned.
// Abort and deadline apply across every poll. Never retry the media offer.
export async function awaitMobileCandidate({poll,alive,deadline,clock=Date.now,delay=()=>new Promise(resolve=>setTimeout(resolve,450))}) {
  while(alive()&&clock()<deadline){
    const result=await poll()
    if(!alive()||clock()>=deadline)return null
    if(result?.status==='connected'&&result.call?.status==='Connected')return result.call
    if(result?.status!=='waiting')return null
    if(clock()>=deadline)return null
    await delay()
  }
  return null
}
