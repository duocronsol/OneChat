import {test} from 'node:test'
import assert from 'node:assert/strict'
import {formatNativeReply,insertNativeReply} from '../src/utils/nativeQuickReply.js'
const people=[{self:true,name:'Agent A'},{self:false,name:'Agent B'}]
test('native DM placeholders use actual conversation members',()=>{
 assert.equal(formatNativeReply('Hi {{first_name}} from {{agent}}','DM',people),'Hi Agent from Agent A')
 assert.equal(formatNativeReply('{{name}}','DM',people),'Agent B')
})
test('group placeholders never guess an arbitrary recipient',()=>{
 assert.equal(formatNativeReply('Hi {{name}} from {{agent}}','Group',people),'Hi {{name}} from Agent A')
})
test('insertion preserves draft and respects length bound',()=>{
 assert.deepEqual(insertNativeReply('abc def','XYZ',1,3),{value:'aXYZ def',cursor:4})
 assert.equal(insertNativeReply('abc','xy',3,3,4),null)
})
