const states=[
 ['Planned','Pending delivery','lucide-clock'],
 ['Sending','Sending','lucide-loader'],
 ['Submitted','Submitted','lucide-check'],
 ['Delivered','Delivered','lucide-check-check'],
 ['Read','Read','lucide-check-check'],
 ['Failed','Failed','lucide-alert-circle'],
 ['Unknown','Unconfirmed','lucide-alert-circle'],
 ['Cancelled','Cancelled','lucide-ban']
]
export function deliveryItems(counts){
 if(!counts||typeof counts!=='object')return []
 return states.filter(([key])=>Number.isInteger(counts[key])&&counts[key]>0).map(([state,label,icon])=>({state,label,icon,count:counts[state]}))
}
