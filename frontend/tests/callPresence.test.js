import {test} from 'node:test'
import assert from 'node:assert/strict'
import {canCallAgent,callPresence,presenceMessage,participantLabel,presenceDetail} from '../src/utils/callPresence.js'
test('advisory presence gates dialing, not messaging',()=>{
 const row={extension:'2345',self:false,call_presence:'Available'}
 assert.equal(canCallAgent(row),true)
 for(const state of ['Busy','Away','Do not disturb','Unknown']){assert.equal(canCallAgent({...row,call_presence:state}),false);assert.ok(presenceMessage({...row,call_presence:state}))}
 assert.equal(canCallAgent({...row,self:true}),false)
 assert.equal(canCallAgent({...row,extension:null}),false)
 assert.equal(callPresence({availability:'Available'}),'Unknown')
})

test('only the browser-owned call identifies its participants',()=>{
 const active={role:'caller',caller:'a',callee:'b',peer_name:'Nupur',status:'Connected'}
 assert.equal(participantLabel({user:'a',self:true},active),'On call with Nupur')
 assert.equal(participantLabel({user:'b'},active),'On call with you')
 assert.equal(participantLabel({user:'c',call_presence:'Busy'},active),'')
 assert.equal(participantLabel({user:'b'},{...active,status:'Completed'}),'')
 assert.equal(participantLabel({user:'b',self:true},{...active,role:'callee',peer_name:'Agent A'}),'On call with Agent A')
})

test('detail never grants dial capacity or displays unknown raw status',()=>{
 for(const detail of ['Ringing','Connecting','On hold','On call']){
   const row={extension:'2345',call_presence:'Busy',call_detail:detail}
   assert.equal(presenceDetail(row),detail)
   assert.equal(canCallAgent(row),false)
 }
 assert.equal(presenceDetail({call_presence:'Busy',call_detail:'private payload'}),'Busy')
 assert.equal(presenceDetail({call_presence:'Away',call_detail:'On call'}),'Away')
})
