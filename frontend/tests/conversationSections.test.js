import {test} from 'node:test'
import assert from 'node:assert/strict'
import {INTERNAL_SECTIONS,emptySections,mergePage,loadedUnread,scopeKey,sectionExpanded,compatibleInternalScope} from '../src/utils/conversationSections.js'
test('fixed Raven-style order with independent section objects',()=>{
  assert.deepEqual(INTERNAL_SECTIONS.map(s=>s.kind),['Channel','Group','DM'])
  const sections=emptySections()
  sections.Channel.rows.push({name:'a'})
  assert.equal(sections.DM.rows.length,0)
})
test('page merge deduplicates and rejects cross-kind rows',()=>{
  const rows=mergePage([{name:'a',kind:'Channel',unread:0}],[{name:'a',kind:'Channel',unread:2},{name:'b',kind:'DM'},{name:'c',kind:'Channel'}],'Channel')
  assert.deepEqual(rows.map(r=>r.name),['a','c'])
  assert.equal(loadedUnread(rows),1)
})
test('search and selected conversation remain visible even in collapsed section',()=>{
  assert.equal(sectionExpanded({DM:true},'DM','x',[{name:'x'}],''),true)
  assert.equal(sectionExpanded({DM:true},'DM',null,[],'query'),true)
  assert.equal(sectionExpanded({DM:true},'DM',null,[],''),false)
})
test('scope key changes on permission-relevant inbox filters',()=>{
  const base={view:'all',status:'open',activity:'all',search:''}
  assert.notEqual(scopeKey(base,'all'),scopeKey(base,'internal'))
  assert.notEqual(scopeKey(base,'all'),scopeKey({...base,search:'abc'},'all'))
  assert.notEqual(scopeKey(base,'all'),scopeKey({...base,activity:'calls'},'all'))
})

test('personal follow-ups are compatible only with native inbox scope',()=>{
  const base={view:'followups',status:null}
  assert.equal(compatibleInternalScope(base),true)
  for(const filters of [{channel:'a'},{link:'a'},{label:'a'},{status:'resolved'},{view:'overdue'},{view:'mine'}]){
    assert.equal(compatibleInternalScope({...base,...filters}),false)
  }
  assert.notEqual(scopeKey(base,'all'),scopeKey({...base,view:'all'},'all'))
})
