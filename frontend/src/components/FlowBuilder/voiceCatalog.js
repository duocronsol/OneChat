// Native palette metadata: reuse the same node renderer, inspector and graph format.
const out = (id, label, muted = false) => ({ id, label, muted })
const next = [out('default', 'Next')]
const retry = out('max_retries', 'No valid input', true)
const prompt = (required = true) => ({ key: 'prompt', label: 'Spoken prompt', type: 'textarea', required, default: '' })
const number = (key, label, value) => ({ key, label, type: 'number', default: value, half: true })
const assignment = { key: 'assign_on_connect', label: 'Conversation ownership', type: 'select', default: 'keep', options: [{ label: 'Keep existing ownership', value: 'keep' }, { label: 'Assign if unowned after connection', value: 'assign_unowned' }], description: 'Assign only after verified agent media connection. Never replace an existing owner or team.' }
const common = { category: 'voice', color: 'blue', whatsappOnly: true, voiceOnly: true }
export const VOICE_CATALOG = [
  { type: 'voice_call_trigger', category: 'trigger', color: 'blue', whatsappOnly: true,
    label: 'Customer calls on WhatsApp', description: 'Incoming WhatsApp voice call', icon: 'lucide-phone-incoming',
    triggerType: 'WhatsApp Call', hint: 'Published incoming triggers are matched automatically. Only one flow owns a call.',
    fields: [{ key: 'account', label: 'Only on account', type: 'account', description: 'Leave empty for any calling account. Account-specific triggers take precedence.' },
      { key: 'entry_mode', label: 'Start this flow', type: 'select', default: 'incoming', options: [{ label: 'On incoming call', value: 'incoming' }, { label: 'Only from another flow', value: 'linked' }], description: 'Linked-only flows can be invoked from another published voice flow without competing for incoming calls.' }], outputs: next },
  { ...common, type: 'voice_greeting', label: 'Play greeting', description: 'Speak a message to the caller', icon: 'lucide-volume-2',
    fields: [prompt()], outputs: next },
  { ...common, type: 'voice_menu', label: 'Keypad menu', description: 'Route by a pressed telephone key', icon: 'lucide-list',
    fields: [prompt(), number('timeout', 'Wait (seconds)', 10), number('retries', 'Retries', 2),
      { key: 'keys', label: 'Visible keys', type: 'text', default: '123', description: 'Enter keys such as 1230*#. This controls canvas ports, not caller permissions.' }],
    outputs: config => [...[...new Set(String(config.keys ?? '123').split('').filter(key => '0123456789*#'.includes(key)))].map(key => out('digit:' + key, 'Key ' + key)), out('default', 'Other key', true), retry] },
  { ...common, type: 'voice_gather', label: 'Gather digits', description: 'Wait for a bounded number of digits', icon: 'lucide-grid-3x3',
    hint: 'Digits are discarded after collection. Do not use this step for passwords or payment details.',
    fields: [prompt(), number('digits', 'Number of digits', 4), number('timeout', 'Wait (seconds)', 10), number('retries', 'Retries', 2)],
    outputs: [out('default', 'Collected'), retry] },
  { ...common, type: 'voice_timing', label: 'Business hours', description: 'Route by local weekday and time', icon: 'lucide-clock',
    fields: [{ key: 'timezone', label: 'Time zone (IANA)', type: 'text', default: 'UTC', required: true },
      { key: 'start', label: 'Opens at', type: 'time', default: '09:00', half: true },
      { key: 'end', label: 'Closes at', type: 'time', default: '18:00', half: true },
      { key: 'days', label: 'Working days', type: 'voice_days', default: [0, 1, 2, 3, 4], required: true }],
    outputs: [out('in_hours', 'Open'), out('out_of_hours', 'Closed'), out('default','Fallback',true)] },
  { ...common, type: 'voice_transfer', label: 'Transfer call to team', description: 'Queue for an authorized agent', icon: 'lucide-phone-forwarded',
    hint: 'A successful agent claim ends IVR execution. Connect No answer to a fallback.',
    fields: [{ key: 'team', label: 'Team', type: 'team', required: true }, number('timeout', 'Wait (seconds)', 30), assignment],
    outputs: [out('no_answer', 'No answer', true), out('default','Fallback',true)] },
  { ...common, type: 'voice_transfer_user', label: 'Transfer call to agent', description: 'Ring one specific OneChat user',
    icon: 'lucide-user-round', fields: [{ key: 'user', label: 'Agent', type: 'agent', required: true }, number('timeout', 'Wait (seconds)', 30)],
    hint: 'Only this authorized, available agent can answer. Connect No answer to a team, another agent or an end-call action. No automatic widening to other agents.',
    outputs: [out('no_answer', 'No answer / unavailable', true), out('default','Fallback',true)] },
  { ...common, type: 'voice_jump', label: 'Go to voice flow', description: 'Jump to another published voice flow', icon: 'lucide-git-fork',
    fields: [{ key: 'flow', label: 'Destination flow', type: 'voice_flow', required: true }], outputs: [] },
  { type: 'invite_customer_call', label: 'Invite customer to call', description: 'Send a WhatsApp call button in the current chat',
    icon: 'lucide-phone-call', category: 'voice', color: 'blue', whatsappOnly: true,
    fields: [{ key: 'text', label: 'Message', type: 'textarea', required: true, default: '' },
      { key: 'button', label: 'Button label', type: 'text', default: 'Call now', required: true },
      { key: 'ttl_minutes', label: 'Invitation duration (minutes)', type: 'number', default: 15, required: true },
      { key: 'voice_flow', label: 'Optional published voice destination', type: 'voice_flow', description: 'Requires account opt-in. A changed or unavailable destination uses normal inbound routing.' }],
    outputs: [out('sent', 'Sent'), out('error', 'On error', true)],
    hint: 'Requires an enabled calling account, open WhatsApp message window and an authorized automation user. An optional voice destination uses verified invitation correlation. This does not suspend or resume the chat graph.' },
  { ...common, type: 'voice_continue_chat', label: 'Continue in chat', description: 'Ask for consent, end call and send one WhatsApp message',
    icon: 'lucide-message-circle', fields: [{ key: 'message', label: 'Follow-up message', type: 'textarea', required: true, default: '' }],
    hint: 'Caller must press 1 to request a message. The call ends before any send attempt. Requires an open WhatsApp message window and explicit account opt-in. No automatic chat flow resume yet.', outputs: [] },
  { ...common, type: 'voice_hangup', label: 'End call', description: 'Optionally speak a closing message', icon: 'lucide-phone-off',
    fields: [prompt(false)], outputs: [] },
  { ...common, type: 'voice_legacy_jump', hidden: true, label: 'Go to legacy IVR', description: 'Imported legacy jump', icon: 'lucide-git-fork',
    fields: [{ key: 'flow', label: 'Legacy IVR', type: 'legacy_ivr', required: true }], outputs: [] },
  { ...common, type: 'voice_legacy_callback', hidden: true, label: 'Legacy HTTP callback', description: 'Blocked; replace before publication', icon: 'lucide-webhook',
    hint: 'HTTP callbacks are not supported in the voice runtime.', fields: [], outputs: [out('default','Next'),out('http:2xx','Success'),out('http:non2xx','Failure')] },
]
export function isVoiceType(type) { return typeof type === 'string' && type.startsWith('voice_') }
