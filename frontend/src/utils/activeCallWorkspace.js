// Exact typed identity: a pending browser and a handset projection can
// temporarily refer to the same parent. Never count that twice.
export function activeLegCount({inbound,background,outbound,handset,internal,internalSecondary,conference}={}){
 const keys=new Set()
 for(const [kind,row] of [['inbound',inbound],['inbound',background],['outbound',outbound],['inbound',handset],['internal',internal],['internal',internalSecondary],['conference',conference]]){
  if(typeof row?.name==='string'&&row.name)keys.add(kind+':'+row.name)
 }
 return keys.size
}
