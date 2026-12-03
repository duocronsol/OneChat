// A public media peer can be reached by outgoing ICE checks using an
// already gathered host candidate, even if external STUN never replies.
// Do not block the whole call on gathering every possible candidate.
// Non-trickle SDP: send only candidates already in localDescription;
// later peer-reflexive discovery can establish a direct connection.
export function hasCandidate(pc) {
  return /^a=candidate:[^\r\n]+/m.test(pc.localDescription?.sdp || '')
}

export function gatherVoiceIce(pc, signal, { relayConfigured = false, budgetMs = relayConfigured ? 6500 : 2500, graceMs = 500 } = {}) {
  if (signal.aborted) return Promise.reject(new Error('Call cancelled'))
  return new Promise((resolve, reject) => {
    let timer, grace, finished = false
    const finish = (err) => {
      if (finished) return
      finished = true
      clearTimeout(timer)
      clearTimeout(grace)
      pc.removeEventListener('icegatheringstatechange', onChange)
      pc.removeEventListener('icecandidate', onChange)
      signal.removeEventListener('abort', onAbort)
      if (err) reject(err)
      else resolve()
    }
    const onAbort = () => finish(new Error('Call cancelled'))
    const onChange = () => {
      if (signal.aborted) return onAbort()
      if (pc.iceGatheringState === 'complete') {
        return finish(hasCandidate(pc) ? null : new Error('No usable network candidate. Check your browser or network.'))
      }
      // If TURN is configured, give relay gathering the full bounded budget.
      // On direct-only installs, allow a short grace for additional candidates.
      if (!relayConfigured && hasCandidate(pc) && !grace) {
        grace = setTimeout(() => finish(), graceMs)
      }
    }
    timer = setTimeout(() => finish(hasCandidate(pc) ? null : new Error('No usable network candidate. Check your browser or network.')), budgetMs)
    pc.addEventListener('icegatheringstatechange', onChange)
    pc.addEventListener('icecandidate', onChange)
    signal.addEventListener('abort', onAbort, { once: true })
    onChange()
  })
}
