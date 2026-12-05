import {test} from 'node:test'
import assert from 'node:assert/strict'
import {shouldSendOnEnter,composerHeight,clipboardImage} from '../src/utils/internalComposer.js'
test('enter sends, modified enter and IME do not',()=>{
 assert.equal(shouldSendOnEnter({key:'Enter'}),true)
 for(const key of ['shiftKey','ctrlKey','metaKey','altKey','isComposing'])assert.equal(shouldSendOnEnter({key:'Enter',[key]:true}),false)
 assert.equal(shouldSendOnEnter({key:'Enter',keyCode:229}),false)
 assert.equal(shouldSendOnEnter({key:'a'}),false)
})
test('composer grows within a predictable height',()=>{assert.equal(composerHeight(20),56);assert.equal(composerHeight(100),100);assert.equal(composerHeight(900),180)})
test('clipboard captures supported image only, not mixed text or other files',()=>{
 const file={name:'image.png'},items=[{kind:'file',type:'image/png',getAsFile:()=>file}]
 assert.equal(clipboardImage({items,getData:()=>''}),file)
 assert.equal(clipboardImage({items,getData:()=>'text'}),null)
 assert.equal(clipboardImage({items:[{kind:'file',type:'application/pdf',getAsFile:()=>file}]}),null)
})
