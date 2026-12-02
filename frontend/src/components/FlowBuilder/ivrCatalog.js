export const IVR_NODES = {
  greeting: { label: 'Greeting', icon: 'lucide-volume-2', outputs: ['default'], config: { prompt: '' } },
  menu: { label: 'Keypad menu', icon: 'lucide-list', outputs: [...'1234567890*#'.split('').map(digit => 'digit:' + digit), 'default', 'max_retries'], config: { prompt: '', timeout: 10, retries: 2 } },
  gather: { label: 'Gather digits', icon: 'lucide-grid-3x3', outputs: ['default', 'max_retries'], config: { prompt: '', digits: 4, timeout: 10, retries: 2 } },
  timing: { label: 'Business hours', icon: 'lucide-clock', outputs: ['in_hours', 'out_of_hours', 'default'], config: { timezone: 'UTC', start: '09:00', end: '18:00', days: [0, 1, 2, 3, 4] } },
  transfer: { label: 'Transfer to team', icon: 'lucide-phone-forwarded', outputs: ['no_answer', 'completed', 'abandoned', 'default'], config: { team: '', timeout: 30 } },
  goto_flow: { label: 'Go to IVR flow', icon: 'lucide-git-fork', outputs: [], config: { flow: '' } },
  http_callback: { label: 'HTTP callback (not enabled)', icon: 'lucide-webhook', outputs: ['http:2xx', 'http:non2xx', 'default'], config: {} },
  hangup: { label: 'End call', icon: 'lucide-phone-off', outputs: [], config: { prompt: '' } },
}

export function outputLabel(value) {
  if (value.startsWith('digit:')) return 'Key ' + value.slice(6)
  return value.replaceAll('_', ' ')
}
