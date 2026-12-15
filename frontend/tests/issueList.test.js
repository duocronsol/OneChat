import {test} from 'node:test'
import assert from 'node:assert/strict'
import {filterIssueRows} from '../src/utils/issueList.js'
const rows=[{name:'billing',contact_name:'Same customer',subject:'Billing',status:'Open'},
 {name:'support',contact_name:'Same customer',subject:'Support',status:'Open'},
 {name:'old',contact_name:'Same customer',subject:'Old',status:'Resolved'}]
test('same customer retains independent conversation rows',()=>{
 assert.deepEqual(filterIssueRows(rows,'Same customer','Open').map(r=>r.name),['billing','support'])
})
test('search and state are issue-scoped',()=>{
 assert.deepEqual(filterIssueRows(rows,'support','Open').map(r=>r.name),['support'])
 assert.deepEqual(filterIssueRows(rows,'','Resolved').map(r=>r.name),['old'])
 assert.equal(filterIssueRows(rows,'secret','Open').length,0)
})
