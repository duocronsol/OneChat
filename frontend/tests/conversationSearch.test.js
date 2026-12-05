import {test} from 'node:test'
import assert from 'node:assert/strict'
import {isConversationSearchShortcut} from '../src/utils/conversationSearch.js'
test('search shortcut works on Windows and Mac, never in IME',()=>{
 assert.equal(isConversationSearchShortcut({key:'f',ctrlKey:true}),true)
 assert.equal(isConversationSearchShortcut({key:'F',metaKey:true}),true)
 for(const options of [{altKey:true},{shiftKey:true},{isComposing:true},{keyCode:229},{key:'g'}])
  assert.equal(isConversationSearchShortcut({key:'f',ctrlKey:true,...options}),false)
 assert.equal(!!isConversationSearchShortcut({key:'f'}),false)
})
