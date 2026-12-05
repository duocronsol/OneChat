import {test} from 'node:test'
import assert from 'node:assert/strict'
import {deliveryItems} from '../src/utils/mirrorDelivery.js'
test('confirmed delivery counts stay separate from submission or unknown outcomes',()=>{
 const rows=deliveryItems({Submitted:1,Read:2,Unknown:1,Invalid:2})
 assert.deepEqual(rows.map(x=>[x.state,x.count]),[['Submitted',1],['Read',2],['Unknown',1]])
 assert.deepEqual(deliveryItems(null),[])
 assert.deepEqual(deliveryItems({Read:'2',Sent:2,Failed:0}),[])
})
