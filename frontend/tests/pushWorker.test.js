import { test } from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import vm from 'node:vm'
const code=readFileSync(new URL('../public/push-events.js',import.meta.url),'utf8')
function worker(windows=[]) {
 const handlers={}, calls=[]
 const self={addEventListener:(name,fn)=>handlers[name]=fn,registration:{showNotification:(...args)=>{calls.push(args);return Promise.resolve()}},location:{origin:'https://portal.example'},clients:{matchAll:async()=>windows,openWindow:async url=>calls.push(url)}}
 vm.runInNewContext(code,{self,URL})
 return {handlers,calls}
}
test('push displays only fixed generic test payload',async()=>{
 const {handlers,calls}=worker()
 let pending
 handlers.push({data:{json:()=>({version:1,kind:'test',body:'private',url:'https://evil.test'})},waitUntil:p=>pending=p})
 await pending
 assert.equal(calls.length,1)
 assert.equal(calls[0][0],'OneChat')
 assert.ok(!JSON.stringify(calls).includes('private'))
 assert.ok(!JSON.stringify(calls).includes('evil.test'))
})
test('malformed and unsupported payloads ignored',()=>{
 const {handlers,calls}=worker()
 for(const payload of [null,{version:2,kind:'test'},{version:1,kind:'unknown'}])handlers.push({data:{json:()=>payload},waitUntil:()=>assert.fail()})
 handlers.push({data:{json:()=>{throw Error()}},waitUntil:()=>assert.fail()})
 assert.equal(calls.length,0)
})
test('click opens only same-origin OneChat route',async()=>{
 const {handlers,calls}=worker()
 let pending
 handlers.notificationclick({notification:{data:{onechat:true,url:'https://evil.test'},close(){}},waitUntil:p=>pending=p})
 await pending
 assert.equal(calls[0],'https://portal.example/onechat')
})
test('existing OneChat window is focused',async()=>{
 let focused=0
 const {handlers,calls}=worker([{url:'https://portal.example/onechat/inbox',focus:async()=>focused++}])
 let pending
 handlers.notificationclick({notification:{data:{onechat:true},close(){}},waitUntil:p=>pending=p})
 await pending
 assert.equal(focused,1)
 assert.equal(calls.length,0)
})

test('call and message payloads are generic, separate and repeatable',async()=>{
 const {handlers,calls}=worker()
 for(const kind of ['call','message']){
  let pending
  handlers.push({data:{json:()=>({version:1,kind,caller:'private',message:'private'})},waitUntil:p=>pending=p})
  await pending
 }
 assert.equal(calls[0][1].tag,'onechat-push-call')
 assert.equal(calls[0][1].requireInteraction,true)
 assert.equal(calls[1][1].tag,'onechat-push-message')
 assert.equal(calls[1][1].renotify,true)
 assert.ok(!JSON.stringify(calls).includes('private'))
})
