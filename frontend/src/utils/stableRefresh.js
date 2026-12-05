// Preserve stable keyed rows and unchanged object references; the server's
// authorized response remains authoritative (never merge removed rows).
export function sameSnapshot(a,b){return JSON.stringify(a)===JSON.stringify(b)}
export function reconcileRows(previous,next,key='name'){
 const old=new Map(previous.map(row=>[row[key],row]))
 const result=next.map(row=>{const prior=old.get(row[key]);return prior&&sameSnapshot(prior,row)?prior:row})
 return result.length===previous.length&&result.every((r,i)=>r===previous[i])?previous:result
}
export function accessFailure(error){
 return [401,403,404].includes(error?.status)||['PermissionError','AuthenticationError','DoesNotExistError'].includes(error?.exc_type)
}
