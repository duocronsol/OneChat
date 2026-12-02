// Voice steps use the native inspector and canvas; executable contracts live
// in onechat.calling.unified. Never expose an unimplemented live effect.
const output = (id, label, muted = false) => ({ id, label, muted })
const prompt = (required = true) => ({ key: 'prompt', label: 'Spoken text', type: 'textarea', required, default: '' })
const timeout = (value, label = 'Wait (seconds)') => ({ key: 'timeout', label, type: 'number', default: value, required: true, half: true })
const retries = { key: 'retries', label: 'Retries', type: 'number', default: 2, half: true }
const step = (type, label, description, icon, fields, outputs, hint) =>
  ({ type, label, description, icon, category: 'voice', color: 'blue', whatsappOnly: true, fields, outputs, hint })

export const VOICE_TRIGGER = 'incoming_call_trigger'
export function isVoiceType(type) { return type === VOICE_TRIGGER || String(type || '').startsWith('voice_') }

export const VOICE_CATALOG = [
  { type: VOICE_TRIGGER, label: 'Customer makes a call', description: 'Incoming WhatsApp voice call',
    icon: 'lucide-phone-incoming', category: 'trigger', color: 'blue', triggerType: 'WhatsApp Call',
    whatsappOnly: true, fields: [], hint: 'Activate the flow and explicitly map the WhatsApp account to it before live calls use this definition.' },
  step('voice_speak', 'Speak a message', 'Read a greeting or announcement', 'lucide-volume-2',
    [prompt()], null, 'Text is spoken by the voice service. Do not include sensitive customer data.'),
  step('voice_menu', 'Ask with keypad menu', 'Route callers using their keypad', 'lucide-list',
    [prompt(), { key: 'keys', label: 'Accepted keys', type: 'text', default: '12', required: true, description: 'Unique keys, such as 123 or 12*#.' }, timeout(10), retries],
    config => [...new Set(String(config.keys || '12').split('').filter(key => '0123456789*#'.includes(key)))].map(key => output('digit:' + key, 'Key ' + key)).concat([output('default', 'Other key', true), output('max_retries', 'No selection')]),
    'Use the corresponding keypad paths. Add a no-selection fallback.'),
  step('voice_gather', 'Collect digits', 'Wait for a fixed number of digits', 'lucide-grid-3x3',
    [prompt(), { key: 'digits', label: 'Number of digits', type: 'number', default: 4, required: true }, timeout(10), retries],
    [output('default', 'Collected'), output('max_retries', 'No input')],
    'Only the completion outcome is available. Digits are discarded; do not collect passwords or payment information.'),
  step('voice_hours', 'Check business hours', 'Branch on a local weekly schedule', 'lucide-clock',
    [{ key: 'timezone', label: 'Time zone (IANA)', type: 'text', default: 'UTC', required: true },
     { key: 'start', label: 'Opening (HH:MM)', type: 'text', default: '09:00', required: true, half: true },
     { key: 'end', label: 'Closing (HH:MM)', type: 'text', default: '18:00', required: true, half: true },
     { key: 'days', label: 'Days (Monday=0, Sunday=6)', type: 'text', default: '0,1,2,3,4', required: true }],
    [output('in_hours', 'Open'), output('out_of_hours', 'Closed'), output('default', 'Default', true)],
    'Overnight windows belong to their starting day.'),
  step('voice_transfer', 'Transfer call to team', 'Queue a caller for an authorized agent', 'lucide-phone-forwarded',
    [{ key: 'team', label: 'Team', type: 'team', required: true }, timeout(30, 'Answer deadline (seconds)')],
    [output('no_answer', 'No answer'), output('default', 'Fallback', true)],
    'The agent takes ownership when answering. Add a no-answer path; completed-call continuation is not enabled yet.'),
  { type: 'invite_customer_call', label: 'Invite customer to call', description: 'Send a WhatsApp call button in the current chat',
    icon: 'lucide-phone-call', category: 'voice', color: 'blue', whatsappOnly: true,
    fields: [{ key: 'text', label: 'Message', type: 'textarea', required: true, default: '' },
      { key: 'button', label: 'Button label', type: 'text', default: 'Call now', required: true },
      { key: 'ttl_minutes', label: 'Invitation duration (minutes)', type: 'number', default: 15, required: true }],
    outputs: [output('sent', 'Sent'), output('error', 'On error', true)],
    hint: 'Requires an enabled calling account, open WhatsApp message window and an authorized automation user. The customer chooses whether to call. This step does not wait for a call or resume its context.' },
  step('voice_hangup', 'End call', 'Optionally speak a goodbye first', 'lucide-phone-off',
    [prompt(false)], [], 'Ends the current voice session.'),
]
