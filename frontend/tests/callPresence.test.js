import {test} from 'node:test'
import assert from 'node:assert/strict'
import {canCallAgent,callPresence,presenceMessage} from '../src/utils/callPresence.js'
test('advisory presence gates dialing, not messaging',()=>{
 const row={extension:'2345',self:false,call_presence:'Available'}
 assert.equal(canCallAgent(row),true)
 for(const state of ['Busy','Away','Do not disturb','Unknown']){assert.equal(canCallAgent({...row,call_presence:state}),false);assert.ok(presenceMessage({...row,call_presence:state}))}
 assert.equal(canCallAgent({...row,self:true}),false)
 assert.equal(canCallAgent({...row,extension:null}),false)
 assert.equal(callPresence({availability:'Available'}),'Unknown')
})
