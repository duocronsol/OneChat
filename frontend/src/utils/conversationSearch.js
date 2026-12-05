export function isConversationSearchShortcut(event){
  return (event.ctrlKey||event.metaKey)&&!event.altKey&&!event.shiftKey&&!event.isComposing&&event.keyCode!==229&&String(event.key).toLowerCase()==='f'
}
