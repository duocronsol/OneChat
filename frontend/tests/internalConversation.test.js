import test from 'node:test'
import assert from 'node:assert/strict'
import { mergeActivity, mergeThreadList } from '../src/utils/internalConversation.js'
test('membership cutoff filters all old activity even on cache merge',()=>{
  assert.deepEqual(mergeActivity([{name:'a',sequence:1},{name:'b',sequence:2}], [{name:'c',sequence:3}],2),[{name:'c',sequence:3}])
})
test('new call status replaces earlier projection without duplicate card',()=>{
  assert.deepEqual(mergeActivity([{name:'a',sequence:1,call_status:'Ringing'}],[{name:'a',sequence:1,call_status:'Completed'}],0),[{name:'a',sequence:1,call_status:'Completed'}])
})
test('thread list pagination deduplicates',()=>{
  assert.deepEqual(mergeThreadList([{name:'a',unread:1}],[{name:'a',unread:2},{name:'b'}]),[{name:'a',unread:2},{name:'b'}])
})
