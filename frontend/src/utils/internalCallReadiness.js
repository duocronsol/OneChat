export const readinessLabels = Object.freeze({
  ready:'Choose an available agent.',
  paused:'Internal calling is paused by an administrator.',
  agent_required:'You need an enabled OneChat agent account.',
  collaboration_disabled:'Internal collaboration is disabled.',
  schema_pending:'Internal calling requires an application update.',
  relay_missing:'Internal calling needs a configured media relay (TURN).',
  activation_pending:'Internal calling is awaiting activation.',
  extension_missing:'Your internal extension has not been assigned.',
  unavailable:'Could not check internal calling readiness.',
})
export function readinessLabel(reason){
  return readinessLabels[reason]||readinessLabels.unavailable
}
export function relayCandidate(sdp){
  return /^a=candidate:.* typ relay(?: |\r?$)/m.test(sdp||'')
}
export function browserVoiceSupport(scope=globalThis){
  return !!(scope.isSecureContext&&scope.RTCPeerConnection&&scope.navigator?.mediaDevices?.getUserMedia)
}
