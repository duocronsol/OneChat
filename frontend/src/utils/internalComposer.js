// Explicit send shortcut; never submit during IME composition.
export function shouldSendOnEnter(event){
  return event.key==='Enter'&&!event.shiftKey&&!event.ctrlKey&&!event.metaKey&&!event.altKey&&!event.isComposing&&event.keyCode!==229
}
export function composerHeight(scrollHeight){
  return Math.max(56,Math.min(180,Number(scrollHeight)||0))
}
export function clipboardImage(clipboard){
  // Preserve plain/rich text paste; capture an image only on image-only paste.
  if(clipboard?.getData?.('text/plain'))return null
  const items=Array.from(clipboard?.items||[])
  const image=items.find(i=>i.kind==='file'&&['image/png','image/jpeg','image/webp'].includes(i.type))
  return image?.getAsFile?.()||null
}
