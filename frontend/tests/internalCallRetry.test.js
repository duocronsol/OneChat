import {test} from 'node:test'
import assert from 'node:assert/strict'
import {retryCallRequest,callError,isCallConflict} from '../src/utils/internalCallRetry.js'
const conflict=Object.assign(new Error('/api/method/onechat.call QueryDeadlockError'),{exc_type:'QueryDeadlockError'})
test('fresh RPC after explicit transaction conflict keeps same payload',async()=>{
 const args={name:'session',token:'device',sdp:'offer'},seen=[],delays=[]
 const result=await retryCallRequest(async(m,a)=>{seen.push(a);if(seen.length<3)throw conflict;return 'ok'},'put_description',args,{wait:async ms=>delays.push(ms)})
 assert.equal(result,'ok');assert.equal(seen.length,3);assert.ok(seen.every(a=>a===args));assert.deepEqual(delays,[100,250])
})
test('retry is bounded and excludes network/permission errors',async()=>{
 let n=0;await assert.rejects(retryCallRequest(async()=>{n++;throw conflict},'ice_config',{}, {wait:async()=>{}}),/QueryDeadlockError/);assert.equal(n,4)
 n=0;await assert.rejects(retryCallRequest(async()=>{n++;throw new Error('network')},'start',{}, {wait:async()=>{}}),/network/);assert.equal(n,1)
 n=0;await assert.rejects(retryCallRequest(async()=>{n++;throw conflict},'unrelated',{}, {wait:async()=>{}}));assert.equal(n,1)
})
test('cancelled generation is not retried',async()=>{
 let current=true,n=0
 await assert.rejects(retryCallRequest(async()=>{n++;throw conflict},'poll',{}, {current:()=>current,wait:async()=>{current=false}}),/Call cancelled/)
 assert.equal(n,1)
})
test('friendly call error does not expose API URL',()=>{
 assert.equal(isCallConflict(conflict),true)
 assert.equal(callError(conflict),'The call is temporarily busy. Please try again.')
 assert.equal(callError({message:'/api/method/xyz PermissionError',exc_type:'PermissionError',messages:['Call is not available.']}),'Call is not available.')
 assert.equal(callError({message:'/api/method/xyz PermissionError',exc_type:'PermissionError'}),'Call connection failed. Please try again.')
})
