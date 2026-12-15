import test from 'node:test'
import assert from 'node:assert/strict'
import {teamScope,teamCursor,mergeTeamPage,displayedTeams} from '../src/utils/teamSurface.js'
test('groups surface uses only group and channel scope, with server mention filter',()=>{
  assert.deepEqual(teamScope('all',' x '),{kinds:['Group','Channel'],view:'all',query:'x'})
  assert.deepEqual(teamScope('channels',''),{kinds:['Channel'],view:'all',query:''})
  assert.deepEqual(teamScope('mentions',null),{kinds:['Group','Channel'],view:'mentions',query:''})
  assert.equal(teamScope('__proto__','a'.repeat(120)).query.length,100)
})
test('cursor pages ignore DMs, wrong kind, and duplicate row identifiers',()=>{
  const row={name:'one',kind:'Group'}
  assert.deepEqual(mergeTeamPage([row],[row,{name:'two',kind:'DM'},{name:'three',kind:'Channel'},null],'Group'),[row])
  assert.deepEqual(mergeTeamPage([], [row], 'DM'), [])
})
test('pinned rows stay first and channel view does not include groups',()=>{
  const group={kind:'Group',name:'first',pinned:true,last_activity:'2026-12-01'}
  const channel={kind:'Channel',name:'second',pinned:false,last_activity:'2026-12-03'}
  const sections={Group:{rows:[group]},Channel:{rows:[channel]}}
  assert.deepEqual(displayedTeams(sections,'all'),{pinned:[group],recent:[channel]})
  assert.deepEqual(displayedTeams(sections,'channels'),{pinned:[],recent:[channel]})
})
test('only the three expected cursor fields can affect follow-up requests',()=>{
  assert.deepEqual(teamCursor({before_time:'timestamp',before_name:'team',before_pin:1,kind:'DM',view:'all'}),{before_time:'timestamp',before_name:'team',before_pin:1})
  assert.equal(teamCursor({before_time:'timestamp',before_name:'team',before_pin:2}),null)
})
