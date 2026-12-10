// Local SPA ownership. A sibling can join only through an existing exact
// WhatsApp claim; the server still proves same device and held media.
export function createMediaOwner(){
 const owners=new Set()
 return {
  claim(kind){
   if(owners.size||!['internal','whatsapp','conference'].includes(kind))return null
   const owner=Object.freeze({kind});owners.add(owner);return owner
  },
  join(parent,kind){
   const next=kind||'whatsapp'
   if(owners.size!==1||!owners.has(parent)||parent.kind==='conference'||!['whatsapp','internal'].includes(next)|| (parent.kind==='internal'&&kind!=='whatsapp'))return null
   const owner=Object.freeze({kind:next});owners.add(owner);return owner
  },
  joinInternal(parent){
   if(owners.size!==1||!owners.has(parent)||parent.kind!=='internal')return null
   const owner=Object.freeze({kind:'internal'});owners.add(owner);return owner
  },
  promote(claim){
   if(owners.size!==1||!owners.has(claim)||claim.kind!=='internal')return null
   const next=Object.freeze({kind:'conference'});owners.delete(claim);owners.add(next);return next
  },
  release(claim){return !!claim&&owners.delete(claim)},
  owns(claim){return !!claim&&owners.has(claim)},
  current(){return owners.values().next().value?.kind||null},
  count(){return owners.size}
 }
}
export const callMediaOwner=createMediaOwner()
