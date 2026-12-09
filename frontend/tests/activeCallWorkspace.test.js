import test from 'node:test'
import assert from 'node:assert/strict'
import {activeLegCount} from '../src/utils/activeCallWorkspace.js'
test('count exact parent once when handset wins and browser is pending',()=>{
 assert.equal(activeLegCount({inbound:{name:'a'},handset:{name:'a'},background:{name:'b'}}),2)
})
test('different transports with same text key remain independent',()=>{
 assert.equal(activeLegCount({inbound:{name:'a'},outbound:{name:'a'},internal:{name:'a'}}),3)
 assert.equal(activeLegCount({inbound:{},handset:null}),0)
})
