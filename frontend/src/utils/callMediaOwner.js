// Local SPA ownership. A sibling can join only through an existing exact
// WhatsApp claim; the server still proves same device and held media.
export function createMediaOwner(){
 const owners=new Set()
 return {
  claim(kind){
   if(owners.size||!['internal','whatsapp'].includes(kind))return null
   const owner=Object.freeze({kind});owners.add(owner);return owner
  },
  join(parent){
   if(owners.size!==1||!owners.has(parent)||parent.kind!=='whatsapp')return null
   const owner=Object.freeze({kind:'whatsapp'});owners.add(owner);return owner
  },
  release(claim){return !!claim&&owners.delete(claim)},
  owns(claim){return !!claim&&owners.has(claim)},
  current(){return owners.values().next().value?.kind||null},
  count(){return owners.size}
 }
}
export const callMediaOwner=createMediaOwner()
