import test from 'node:test'
import assert from 'node:assert/strict'
import { readFileSync } from 'node:fs'
import { breakdown, completedCount, projectPercent, statusMeta } from '../src/utils/issueInsight.js'
test('summary uses full authorized counts and renders configurable statuses proportionally',()=>{
  const summary = {total:44,statuses:[{status:'Custom stage',count:23},{status:'Resolved',count:21}]}
  const result = breakdown(summary)
  assert.equal(result.length,2)
  assert.equal(result[0].status,'Custom stage')
  assert.equal(result[0].percent,23/44*100)
  assert.equal(completedCount(summary),21)
  assert.equal(result[1].theme,'green')
})
test('no chart for inaccessible, empty or inconsistent data; actual project progress is bounded',()=>{
  assert.deepEqual(breakdown(null),[])
  assert.deepEqual(breakdown({total:0,statuses:[]}),[])
  assert.deepEqual(breakdown({total:100,statuses:[{status:'Open',count:1}]}),[])
  assert.equal(projectPercent(null),null)
  assert.equal(projectPercent(''),null)
  assert.equal(projectPercent(67.4),67)
  assert.equal(projectPercent(103),100)
  assert.equal(statusMeta('Custom stage').theme,'gray')
})
test('overview drills into existing issue-scoped history and records and never uses contact analytics',()=>{
  const source = readFileSync(new URL('../src/components/Inbox/IssueCustomerContext.vue',import.meta.url),'utf8')
  for (const token of ['customer_insights','project_task_insights','IssueMetricCard','IssueStatusBreakdown','taskAllowed','insights.value = {}','generation','onBeforeUnmount','View all tickets','View all projects','projectPercent']) assert.ok(source.includes(token),token)
  assert.ok(!source.includes('onechat.inbox.customer.profile'))
  assert.ok(!source.includes('onechat.inbox.customer.scores'))
  assert.ok(source.includes("if (key === 'conversations') { emit('history')"))
})
