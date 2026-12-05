import {test} from 'node:test'
import assert from 'node:assert/strict'
import {reconcileRows,sameSnapshot,accessFailure} from '../src/utils/stableRefresh.js'
test('unchanged rows and empty lists retain identity',()=>{
 const old=[{name:'a',unread:0},{name:'b',unread:1}]
 assert.equal(reconcileRows(old,structuredClone(old)),old)
 const empty=[];assert.equal(reconcileRows(empty,[]),empty)
 const next=reconcileRows(old,[{name:'b',unread:1},{name:'a',unread:2}])
 assert.equal(next[0],old[1]);assert.notEqual(next[1],old[0])
 assert.deepEqual(reconcileRows(old,[{name:'a',unread:0}]),[old[0]])
})
test('permission failures are not treated as ordinary refresh errors',()=>{
 assert.equal(accessFailure({status:403}),true)
 assert.equal(accessFailure({exc_type:'PermissionError'}),true)
 assert.equal(accessFailure({exc_type:'QueryDeadlockError'}),false)
 assert.equal(accessFailure({status:503}),false)
 assert.equal(sameSnapshot(null,null),true)
})
