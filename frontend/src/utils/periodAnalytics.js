const COUNTS=['total','completed','missed','agent_connected','transferred_calls','handoffs']
const SAMPLES=['wait_sum','wait_count','duration_sum','duration_count','after_sum','after_count']
export function mergeAnalytics(a={},b={}){
 const out={}
 for(const key of COUNTS)out[key]=(a[key]||0)+(b[key]||0)
 out.samples={}
 for(const key of SAMPLES)out.samples[key]=(a.samples?.[key]||0)+(b.samples?.[key]||0)
 const s=out.samples
 out.answer_rate=out.total?Math.round(1000*out.agent_connected/out.total)/10:null
 out.average_wait_seconds=s.wait_count?Math.round(s.wait_sum/s.wait_count):null
 out.average_duration_seconds=s.duration_count?Math.round(s.duration_sum/s.duration_count):null
 out.average_after_handoff_seconds=s.after_count?Math.round(s.after_sum/s.after_count):null
 out.duration_sample=s.duration_count
 out.statuses={}
 for(const source of [a.statuses||{},b.statuses||{}])for(const [k,v] of Object.entries(source))out.statuses[k]=(out.statuses[k]||0)+v
 const days=new Map()
 for(const source of [a.daily||[],b.daily||[]])for(const day of source){
   const old=days.get(day.day)||{day:day.day,total:0,connected:0,missed:0}
   days.set(day.day,{day:day.day,total:old.total+day.total,connected:old.connected+day.connected,missed:old.missed+day.missed})
 }
 out.daily=[...days.values()].sort((a,b)=>a.day.localeCompare(b.day))
 return out
}
export function appendPeriod(report,page){
 if(!['Inbound','Outbound','Internal'].includes(page.direction))throw new Error('Invalid analytics direction')
 return {...report,transports:{...report.transports,[page.direction]:mergeAnalytics(report.transports[page.direction],page.summary)},total:mergeAnalytics(report.total,page.summary)}
}
