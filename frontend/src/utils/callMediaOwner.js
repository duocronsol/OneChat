// Local SPA admission fence, not a replacement for server capacity locks.
export function createMediaOwner(){
 let owner=null
 return {
  claim(kind){
   if(owner||!['internal','whatsapp'].includes(kind))return null
   owner=Object.freeze({kind})
   return owner
  },
  release(claim){if(claim&&claim===owner){owner=null;return true}return false},
  owns(claim){return !!claim&&claim===owner},
  current(){return owner?.kind||null}
 }
}
export const callMediaOwner=createMediaOwner()
