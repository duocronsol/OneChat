import { reactive, watch } from 'vue'
import { call } from 'frappe-ui'
import { session } from '@/data/session'
import { translate as __ } from '@/translation'

const METHOD = 'onechat.workspace.notifications.'
const CLAIM_PREFIX = 'onechat-alerted-'
const CLAIM_TTL = 60000

export const TONES = [
  { value: 'chime', label: 'Chime' },
  { value: 'pop', label: 'Pop' },
  { value: 'ding', label: 'Ding' },
  { value: 'soft', label: 'Soft' },
]

export const EVENTS = [
  { key: 'internal_messages', label: 'Internal messages', description: 'New direct messages and channel messages outside muted conversations' },
  { key: 'internal_unread_reminders', label: 'Internal unread reminders', description: 'Repeat every 10 seconds while internal messages remain unread' },
  { key: 'unanswered_messages', label: 'Unread customer message reminders', description: 'Repeat every 10 seconds for your unread, unanswered messages until read, answered, resolved or snoozed' },
  { key: 'incoming_calls', label: 'Incoming calls', description: 'Repeat the ringtone while a call is waiting for you' },
  {
    key: 'new_chat',
    label: 'New chats in my inbox',
    description: 'A customer starts or reopens a chat assigned to you',
  },
  { key: 'my_messages', label: 'Messages in my chats', description: 'New messages in chats assigned to you' },
  { key: 'mentions', label: '@mentions', description: 'A teammate mentions you in an internal note' },
  { key: 'assigned', label: 'Chats assigned to me', description: 'Someone or a rule assigns a chat to you' },
  { key: 'reminders', label: 'Reminders and snoozes', description: 'A follow-up is due or a snoozed chat comes back' },
  { key: 'payments', label: 'Payments received', description: 'A customer pays a request in a chat assigned to you' },
]

const SHAPES = {
  ring: [
    { type: 'triangle', freq: 660, at: 0, length: 0.32 },
    { type: 'triangle', freq: 880, at: 0.36, length: 0.32 },
    { type: 'triangle', freq: 660, at: 0.8, length: 0.32 },
    { type: 'triangle', freq: 880, at: 1.16, length: 0.32 },
  ],
  chime: [
    { type: 'sine', freq: 880, at: 0, length: 0.18 },
    { type: 'sine', freq: 1320, at: 0.12, length: 0.3 },
  ],
  pop: [
    { type: 'sine', freq: 520, at: 0, length: 0.08 },
    { type: 'sine', freq: 780, at: 0.06, length: 0.1 },
  ],
  ding: [{ type: 'sine', freq: 1046, at: 0, length: 0.55 }],
  soft: [
    { type: 'triangle', freq: 523, at: 0, length: 0.22 },
    { type: 'triangle', freq: 659, at: 0.16, length: 0.3 },
  ],
}

export const notifications = reactive({
  loaded: false,
  audioReady: false,
  settings: {
    desktop: 1,
    events: { internal_messages: 1, internal_unread_reminders: 1, unanswered_messages: 1, incoming_calls: 1, new_chat: 1, my_messages: 1, mentions: 1, assigned: 1, reminders: 1, payments: 1, all_messages: 0 },
    sound: 1,
    tone: 'chime',
    volume: 70,
    quiet: 0,
    quiet_from: '21:00',
    quiet_to: '08:00',
    tab_badge: 1,
    feed_scope: 'onechat',
  },
  permission: supported() ? Notification.permission : 'unsupported',
})

let audio = null

function supported() {
  return typeof window !== 'undefined' && 'Notification' in window
}

function context() {
  const Context = window.AudioContext || window.webkitAudioContext
  if (!Context) return null
  if (!audio) {
    audio = new Context()
    audio.addEventListener('statechange', () => { notifications.audioReady = audio.state === 'running' })
  }
  return audio
}

async function unlockAudio() {
  const ctx = context()
  if (!ctx) return
  try { if (ctx.state !== 'running') await ctx.resume() } catch { return }
  notifications.audioReady = ctx.state === 'running'
}


export async function enableSound() {
  await unlockAudio()
  if (notifications.audioReady) playTone()
}

export async function loadNotificationSettings() {
  try {
    Object.assign(notifications.settings, await call(`${METHOD}get`))
  } catch {
    return
  } finally {
    notifications.loaded = true
  }
}

export async function saveNotificationSettings(patch) {
  const previous = JSON.parse(JSON.stringify(notifications.settings))
  Object.assign(notifications.settings, patch)
  try {
    Object.assign(notifications.settings, await call(`${METHOD}save`, { values: JSON.stringify(notifications.settings) }))
  } catch (error) {
    Object.assign(notifications.settings, previous)
    throw error
  }
}

export async function requestPermission() {
  if (!supported()) return 'unsupported'
  notifications.permission = await Notification.requestPermission()
  return notifications.permission
}

export function playTone(tone = notifications.settings.tone, volume = notifications.settings.volume) {
  const ctx = context()
  if (!ctx || ctx.state !== 'running' || Number(volume) <= 0) return
  const gain = Math.max(0, Math.min(1, volume / 100)) * (tone === 'ring' ? 0.6 : 0.35)
  const start = ctx.currentTime + 0.01
  for (const note of SHAPES[tone] || SHAPES.chime) {
    const oscillator = ctx.createOscillator()
    const envelope = ctx.createGain()
    oscillator.type = note.type
    oscillator.frequency.value = note.freq
    envelope.gain.setValueAtTime(0.0001, start + note.at)
    envelope.gain.exponentialRampToValueAtTime(Math.max(gain, 0.0002), start + note.at + 0.015)
    envelope.gain.exponentialRampToValueAtTime(0.0001, start + note.at + note.length)
    oscillator.connect(envelope).connect(ctx.destination)
    oscillator.start(start + note.at)
    oscillator.stop(start + note.at + note.length + 0.05)
  }
}

function minutes(value) {
  const [hours, mins] = String(value || '00:00')
    .split(':')
    .map(Number)
  return hours * 60 + mins
}

export function inQuietHours(settings = notifications.settings, date = new Date()) {
  if (!settings.quiet) return false
  const now = date.getHours() * 60 + date.getMinutes()
  const from = minutes(settings.quiet_from)
  const to = minutes(settings.quiet_to)
  if (from === to) return false
  return from < to ? now >= from && now < to : now >= from || now < to
}

function claim(key) {
  try {
    const now = Date.now()
    const seen = Number(localStorage.getItem(CLAIM_PREFIX + key) || 0)
    if (now - seen < CLAIM_TTL) return false
    localStorage.setItem(CLAIM_PREFIX + key, String(now))
    for (let index = localStorage.length - 1; index >= 0; index -= 1) {
      const name = localStorage.key(index)
      if (name?.startsWith(CLAIM_PREFIX) && now - Number(localStorage.getItem(name) || 0) > CLAIM_TTL) localStorage.removeItem(name)
    }
  } catch {
    return true
  }
  return true
}

function icon() {
  return document.querySelector('link[rel="icon"]')?.href || undefined
}

function showDesktop({ key, title, body, onOpen, persistent = false, repeat = false }) {
  if (!supported() || notifications.permission !== 'granted') return
  try {
    const popup = new Notification(title, { body, tag: key, icon: icon(), silent: true, requireInteraction: persistent, renotify: repeat })
    popup.onclick = () => {
      window.focus()
      onOpen?.()
      popup.close()
    }
    return popup
  } catch {
    return
  }
}

export function alertUser({ key, kind, title, body, onOpen, activeHere = false }) {
  const settings = notifications.settings
  if (!notifications.loaded || !settings.events[kind]) return
  if (activeHere && document.visibilityState === 'visible') return
  if (inQuietHours(settings)) return
  if (!claim(key)) return

  if (settings.sound) playTone()
  if (settings.desktop && document.visibilityState !== 'visible') showDesktop({ key, title, body, onOpen })
}

export function ringIncoming(key, onOpen, first = false) {
  const settings = notifications.settings
  if (!notifications.loaded || !settings.events.incoming_calls || inQuietHours(settings)) return
  if (settings.sound && notifications.audioReady && claim(`ring-${key}-${Math.floor(Date.now() / 3000)}`)) playTone('ring')
  if (first && settings.desktop && notifications.permission === 'granted' && claim(`call-notice-${key}`)) {
    return showDesktop({ key: `call-${key}`, title: __('Incoming OneChat call'), body: __('Open OneChat to answer the call.'), onOpen, persistent: true })
  }
}

export function sendTest() {
  playTone()
  showDesktop({
    key: `test-${Date.now()}`,
    title: __('OneChat notifications are on'),
    body: __('This is how new messages will appear.'),
  })
}

export function classify(data, me = session.user.name) {
  const contact = data?.contact
  if (!contact) return null
  const message = data.message
  const incoming = message && message.type === 'Incoming' && message.content_type !== 'reaction'
  const mine = contact.assigned_to === me
  const events = notifications.settings.events

  if (!mine) return null
  if (data.assigned && mine && data.assigned_by !== me && events.assigned) return 'assigned'
  if (!incoming) return null
  if (data.new_chat && events.new_chat) return 'new_chat'
  if (mine && events.my_messages) return 'my_messages'
  return null
}

let badgeStarted = false

export function startTabBadge(count) {
  if (badgeStarted) return
  badgeStarted = true

  const apply = () => {
    const value = notifications.settings.tab_badge ? count() : 0
    const base = document.title.replace(/^\(\d+\+?\) /, '')
    const next = value ? `(${value > 99 ? '99+' : value}) ${base}` : base
    if (document.title !== next) document.title = next
  }

  watch([count, () => notifications.settings.tab_badge], apply, { immediate: true })

  const head = document.querySelector('head')
  if (head) new MutationObserver(apply).observe(head, { subtree: true, childList: true, characterData: true })
}

let notificationsStarted = false
export function startNotifications() {
  if (notificationsStarted) return
  notificationsStarted = true
  window.addEventListener('pointerdown', unlockAudio)
  window.addEventListener('keydown', unlockAudio)
  if (supported()) {
    document.addEventListener('visibilitychange', () => (notifications.permission = Notification.permission))
  }
  loadNotificationSettings()
}


// One reminder per device/time slot (rather than a burst per conversation).
// Server re-evaluates eligibility and outstanding replies on every tick.
let replyTimer
let replyBusy = false
let replyPopup
let replyEpoch=0
export function invalidateReplyAlerts(){++replyEpoch;replyPopup?.close();replyPopup=undefined}
export function startReplyReminders(onOpen) {
  if (replyTimer) return
  const tick = async () => {
    if (replyBusy || !notifications.loaded) return
    const settings = notifications.settings
    if (!settings.events.unanswered_messages || inQuietHours(settings)) {
      replyPopup?.close()
      replyPopup = undefined
      return
    }
    replyBusy = true
    const epoch=replyEpoch
    try {
      const result = await call('onechat.inbox.reply_reminders.pending')
      if (epoch!==replyEpoch || !notifications.settings.events.unanswered_messages || inQuietHours()) return
      const rows = result.rows || []
      if (!rows.length) { replyPopup?.close(); replyPopup = undefined; return }
      if (!claim(`reply-${session.user.name}-${Math.floor(Date.now()/10000)}`)) return
      if (settings.sound && notifications.audioReady) playTone()
      if (settings.desktop) {
        const count = result.limited ? '100+' : String(rows.length)
        replyPopup = showDesktop({
          key: 'onechat-pending-replies',
          title: __('Unread customer messages'),
          body: __('{0} of your conversations have unread messages awaiting a reply.').replace('{0}', count),
          persistent: true, repeat: true,
          onOpen: () => onOpen(rows[0].contact, rows[0].issue),
        })
      }
    } catch {
      // Do not ring from stale or unauthorized snapshots.
      replyPopup?.close()
      replyPopup = undefined
    } finally { replyBusy = false }
  }
  replyTimer = setInterval(tick, 10000)
  window.addEventListener('online', tick)
  window.addEventListener('focus', tick)
}

// Site-authorized snapshot, generic alerts only. Do not ring from stale
// cached thread data. A visible thread marks itself read through its API.
let internalTimer, internalBusy=false, internalPopup, internalEpoch=0
export function invalidateInternalAlerts(){++internalEpoch;internalPopup?.close();internalPopup=undefined}
let internalPrevious=new Map(), internalInitialized=false
export function startInternalAlerts(onOpen,enabled){
  if(internalTimer)return
  async function tick(){
    if(internalBusy||!notifications.loaded||!enabled())return
    const settings=notifications.settings
    if(!settings.events.internal_messages||inQuietHours(settings)){
      internalPopup?.close();internalPopup=undefined;internalPrevious.clear();internalInitialized=false;return
    }
    internalBusy=true
    const epoch=internalEpoch
    try{
      const result=await call('onechat.collaboration.alerts.pending')
      const rows=result.rows||[]
      if(epoch!==internalEpoch||!notifications.settings.events.internal_messages||inQuietHours()||!enabled())return
      const fresh=rows.some(r=>!internalPrevious.has(r.thread)||internalPrevious.get(r.thread)<r.sequence)
      internalPrevious=new Map(rows.map(r=>[r.thread,r.sequence]))
      const initial=!internalInitialized;internalInitialized=true
      if(!rows.length){internalPopup?.close();internalPopup=undefined;return}
      const repeating=!!settings.events.internal_unread_reminders
      if(!repeating&&(!fresh||initial))return
      if(!claim('internal-unread-'+session.user.name+'-'+Math.floor(Date.now()/10000)))return
      if(settings.sound&&notifications.audioReady)playTone()
      if(settings.desktop){
        internalPopup?.close()
        internalPopup=showDesktop({key:'onechat-internal-unread',title:__('Internal messages'),
          body:__('{0} conversation(s) with unread messages.').replace('{0}',result.limited?'100+':String(rows.length)),
          persistent:repeating,repeat:repeating,onOpen:()=>onOpen(rows[0].thread)})
      }
    }catch{internalPopup?.close();internalPopup=undefined;internalPrevious.clear();internalInitialized=false}
    finally{internalBusy=false}
  }
  internalTimer=setInterval(tick,10000)
  window.addEventListener('online',tick)
  window.addEventListener('focus',tick)
  return tick
}
