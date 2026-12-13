// A stand-in engine that runs inside the page, for `npm run dev` in a plain browser.
// It speaks the same protocol as the real engine (docs/CONTRACT.md) with invented sample data.
// URL options: ?scene=call | proposal | agents | loading | crash   (default: idle, with history)
import type { Agent, AppEvent, CallDetail, CallSummary, EngineMessage, ExitInfo, Message, Proposal, SettingGroup } from '@/types'
import type { Transport, TransportHandlers } from './types'

const now = () => Date.now()
const iso = (msAgo: number) => new Date(now() - msAgo).toISOString()
const MIN = 60_000

function buildSettings(): SettingGroup[] {
  const model = [
    { value: 'claude-haiku-5-5', label: 'Haiku 5.5' },
    { value: 'claude-sonnet-5', label: 'Sonnet 5.0' },
    { value: 'claude-sonnet-5-5', label: 'Sonnet 5.5' },
    { value: 'claude-opus-5-5', label: 'Opus 5.5' },
  ]
  return [
    {
      id: 'conversation', label: 'Conversation', fields: [
        { key: 'pause_seconds', label: 'Pause before replying', type: 'number', help: 'How long you must be quiet before the app asks whether you have finished.', value: 0.6, default: 0.6, applies: 'now', min: 0.2, max: 2.0, step: 0.05, unit: 's' },
        { key: 'finished_threshold', label: 'How sure it must be that you finished', type: 'number', help: 'Lower replies sooner. Higher gives you more room to think.', value: 0.5, default: 0.5, applies: 'now', min: 0.1, max: 0.95, step: 0.05 },
        { key: 'headphones', label: "I'm wearing headphones", type: 'bool', help: 'Lets you interrupt by speaking. Turn off for speakers, or Claude hears itself.', value: true, default: true, applies: 'now' },
      ],
    },
    {
      id: 'voice', label: 'Voice', fields: [
        { key: 'voice', label: 'Voice', type: 'choice', help: '', value: 'af_heart', default: 'af_heart', applies: 'now', options: [{ value: 'af_heart', label: 'Heart (US, female)' }, { value: 'am_adam', label: 'Adam (US, male)' }, { value: 'bf_emma', label: 'Emma (UK, female)' }] },
        { key: 'speech_speed', label: 'Speaking speed', type: 'number', help: '', value: 1.1, default: 1.1, applies: 'now', min: 0.6, max: 1.8, step: 0.05, unit: '×' },
        { key: 'volume', label: 'Volume', type: 'number', help: '', value: 1.0, default: 1.0, applies: 'now', min: 0, max: 1.5, step: 0.05, unit: '×' },
      ],
    },
    {
      id: 'audio', label: 'Audio devices', fields: [
        { key: 'input_device', label: 'Microphone', type: 'choice', help: 'Empty means the Windows default.', value: null, default: null, applies: 'next_call', options: [{ value: null, label: 'Windows default' }, { value: 'usb', label: 'USB headset microphone' }, { value: 'array', label: 'Laptop microphone array' }] },
        { key: 'output_device', label: 'Speakers', type: 'choice', help: 'Empty means the Windows default.', value: null, default: null, applies: 'next_call', options: [{ value: null, label: 'Windows default' }, { value: 'usb', label: 'USB headset' }] },
      ],
    },
    {
      id: 'recognition', label: 'Speech recognition', fields: [
        { key: 'vocabulary', label: 'Words to listen for', type: 'list', help: 'Names the app tends to mishear. Project names are added for you.', value: ['Orchard', 'Kestrel'], default: [], applies: 'now' },
        { key: 'language', label: 'Language you speak', type: 'choice', help: '', value: 'en', default: 'en', applies: 'now', options: [{ value: 'en', label: 'English' }, { value: 'es', label: 'Spanish' }, { value: 'fr', label: 'French' }] },
      ],
    },
    {
      id: 'claude', label: 'Claude', fields: [
        { key: 'model', label: 'Model for the conversation', type: 'choice', help: '', value: 'claude-sonnet-5-5', default: 'claude-sonnet-5-5', applies: 'next_call', options: model },
        { key: 'instructions', label: 'Extra instructions', type: 'text', multiline: true, help: 'Anything Claude should always know or do in calls.', value: '', default: '', applies: 'next_call' },
      ],
    },
    {
      id: 'projects', label: 'Projects', fields: [
        { key: 'project_roots', label: 'Project folders', type: 'list', folders: true, help: 'Each folder directly inside these is a project.', value: ['D:\\Projects'], default: ['D:\\Projects'], applies: 'now' },
        { key: 'private_files', label: 'Private files', type: 'list', help: 'File name patterns Claude can never read.', value: ['.env', '.env.*', '*.key', '*.pem'], default: ['.env', '.env.*', '*.key', '*.pem'], applies: 'now' },
        { key: 'recent_days', label: 'Recent means touched within', type: 'number', help: '', value: 14, default: 14, applies: 'now', min: 1, max: 90, step: 1, unit: 'days' },
      ],
    },
    {
      id: 'agents', label: 'Starting agents', fields: [
        { key: 'allow_agents', label: 'Let Claude propose new agents', type: 'bool', help: 'Nothing starts until you approve it.', value: true, default: true, applies: 'next_call' },
        { key: 'approve_by_voice', label: 'Approve by voice', type: 'bool', help: 'A clear spoken yes starts the proposed agent. When off, only the Approve button does.', value: true, default: true, applies: 'now' },
        { key: 'project_rules', label: 'Projects where agents may make changes', type: 'project_rules', help: 'Agents are read-only everywhere else.', value: [{ folder: 'D:\\Projects\\orchard-api', allowed_tools: ['Edit', 'Write', 'Bash(npm test)'] }], default: [], applies: 'now' },
      ],
    },
  ]
}

function sampleAgents(): Agent[] {
  return [
    { id: 'a1', name: 'Fix flaky login test', project: 'orchard-api', folder: 'D:\\Projects\\orchard-api', kind: 'interactive', status: 'blocked', started_at: iso(42 * MIN) },
    { id: 'a2', name: 'Migrate to new router', project: 'garden-planner', folder: 'D:\\Projects\\garden-planner', kind: 'background', status: 'busy', started_at: iso(9 * MIN) },
    { id: 'a3', name: 'Write release notes', project: 'notes-sync', folder: 'D:\\Projects\\notes-sync', kind: 'background', status: 'busy', started_at: iso(3 * MIN) },
    { id: 'a4', name: 'Explore caching options', project: 'orchard-api', folder: 'D:\\Projects\\orchard-api', kind: 'interactive', status: 'idle', started_at: iso(3 * 60 * MIN) },
    { id: 'a5', name: 'Tidy dependencies', project: 'notes-sync', folder: 'D:\\Projects\\notes-sync', kind: 'interactive', status: 'idle', started_at: iso(26 * 60 * MIN) },
  ]
}

function sampleEvents(): AppEvent[] {
  return [
    { id: 'e1', kind: 'sent', title: 'Claude Voice sent your message to Migrate to new router in garden-planner', text: 'Please keep the old route names working.', time: iso(24 * MIN) },
    { id: 'e2', kind: 'reply', title: 'Migrate to new router in garden-planner replied', text: 'Done. The old names now redirect to the new routes.\n\nI added a test for each of the fourteen names. Two of them were already unused, so I marked those for removal and left them working for now.\n\nNothing is deployed yet.', time: iso(15 * MIN) },
    { id: 'e3', kind: 'finished', title: 'Write release notes in notes-sync finished', text: 'The notes for 2.4 are ready for review.', time: iso(6 * MIN) },
    { id: 'e4', kind: 'blocked', title: 'Fix flaky login test in orchard-api needs you', text: 'Question: Should the test use a fixed clock?\n  Option: Yes\n  Option: No', time: iso(2 * MIN) },
  ]
}

function msg(call: string, n: number, role: Message['role'], text: string, minsAgo: number, extra: Partial<Message> = {}): Message {
  return { id: `${call}-${n}`, call_id: call, role, text, time: iso(minsAgo * MIN), final: true, interrupted: false, ...extra }
}

function pastCalls(): { summaries: CallSummary[]; details: Record<string, CallDetail> } {
  const c1: Message[] = [
    msg('c1', 1, 'user', 'What did I leave unfinished in the garden planner?', 1500),
    msg('c1', 2, 'assistant', 'The router migration is half done. Two screens still use the old navigation, and the tests for the watering schedule are failing.', 1499),
    msg('c1', 3, 'user', 'Okay, remind me about that tomorrow.', 1497),
    msg('c1', 4, 'assistant', "I can't set reminders, but I can propose an agent to finish the migration whenever you like.", 1496, { interrupted: true }),
  ]
  const c2: Message[] = [
    msg('c2', 1, 'user', 'Summarise the last commit in orchard-api.', 4000),
    msg('c2', 2, 'assistant', 'It adds rate limiting to the login route and a test for the lockout message.', 3999),
  ]
  const c3: Message[] = [msg('c3', 1, 'notice', 'Call ended before anyone spoke.', 9000)]
  const all = [
    { id: 'c1', title: 'Garden planner: unfinished work', msgs: c1, ago: 1500 },
    { id: 'c2', title: 'Last commit in orchard-api', msgs: c2, ago: 4000 },
    { id: 'c3', title: 'Empty call', msgs: c3, ago: 9000 },
  ]
  return {
    summaries: all.map((c) => ({ id: c.id, started_at: iso(c.ago * MIN), title: c.title, message_count: c.msgs.length })),
    details: Object.fromEntries(all.map((c) => [c.id, { id: c.id, started_at: iso(c.ago * MIN), messages: c.msgs }])),
  }
}

export class MockTransport implements Transport {
  readonly kind = 'mock' as const
  private h!: TransportHandlers
  private groups = buildSettings()
  private calls = pastCalls()
  private agents = sampleAgents()
  private proposal: Proposal | null = null
  private state: 'loading' | 'off' | 'listening' | 'hearing' | 'thinking' | 'speaking' = 'off'
  private live: Message[] = []
  private callId = ''
  private callCount = 0
  private timers: ReturnType<typeof setTimeout>[] = []
  private levelTimer: ReturnType<typeof setInterval> | undefined
  private lvl = 0
  private scene = new URLSearchParams(typeof location !== 'undefined' ? location.search : '').get('scene') ?? ''

  async connect(h: TransportHandlers) {
    this.h = h
    if (this.scene === 'crash') {
      return {
        running: false,
        exit: { code: 1, log_path: 'logs/engine.log', stderr: ['Traceback (most recent call last):', '  File "voice/engine.py", line 88, in load_models', 'FileNotFoundError: models/kokoro-v1.0.onnx not found', 'Run setup_models.py first.'] } as ExitInfo,
      }
    }
    return { running: true }
  }

  restart = async () => {
    this.reset()
    this.later(300, () => this.hello())
  }

  async send(m: EngineMessage) {
    this.later(20, () => this.handle(m))
  }

  // ---- internals
  private emit(m: EngineMessage) {
    this.h.onMessage(m)
  }
  private later(ms: number, fn: () => void) {
    this.timers.push(setTimeout(fn, ms))
  }
  private reset() {
    this.timers.forEach(clearTimeout)
    this.timers = []
    clearInterval(this.levelTimer)
    this.levelTimer = undefined
    this.state = 'off'
  }
  private setState(s: MockTransport['state'], detail = '') {
    this.state = s
    this.emit({ type: 'status', state: s, detail })
  }
  private emitSettings() {
    this.emit({ type: 'settings', groups: this.groups })
  }
  private emitCalls() {
    this.emit({ type: 'calls', items: this.calls.summaries })
  }
  private emitAgents() {
    this.emit({ type: 'agents', items: this.agents, updated_at: new Date().toISOString(), error: null })
  }

  private hello() {
    if (this.scene === 'loading') {
      this.setState('loading', 'Loading speech models')
      return
    }
    this.setState('loading', 'Loading speech models')
    this.later(this.scene ? 0 : 700, () => {
      this.setState('off')
      this.emitSettings()
      this.emitCalls()
      this.emitAgents()
      this.emit({ type: 'events', items: sampleEvents() })
      if (this.scene === 'call' || this.scene === 'proposal') this.seedCall()
      if (this.scene === 'proposal') this.propose('Check why the login test fails on CI only and fix it if the cause is small.', 'orchard-api', 'D:\\Projects\\orchard-api', true)
      if (this.proposal) this.emit({ type: 'proposal', proposal: this.proposal })
    })
  }

  private startLevels() {
    clearInterval(this.levelTimer)
    this.levelTimer = setInterval(() => {
      const target = this.state === 'hearing' ? 0.25 + Math.random() * 0.65 : this.state === 'listening' ? Math.random() * 0.08 : 0
      this.lvl += (target - this.lvl) * 0.5
      this.emit({ type: 'level', mic: Math.round(this.lvl * 100) / 100 })
    }, 66)
  }

  private newCall() {
    this.callCount++
    this.callId = `live-${this.callCount}`
    this.live = []
  }

  private put(role: Message['role'], text: string, extra: Partial<Message> = {}): Message {
    const m: Message = { id: `${this.callId}-${this.live.length + 1}`, call_id: this.callId, role, text, time: new Date().toISOString(), final: true, interrupted: false, ...extra }
    this.live.push(m)
    this.emit({ type: 'message', message: m })
    return m
  }

  /** A call in progress with a long transcript, for screenshots. The last reply is still streaming. */
  private seedCall() {
    this.newCall()
    this.state = 'speaking'
    const rows: [Message['role'], string, number, Partial<Message>?][] = [
      ['notice', 'Call started', 12],
      ['user', 'Good morning. What is running right now?', 11],
      ['assistant', 'Morning. Three agents are active. One is waiting on you: the login test fix in orchard-api. Two are busy, the router migration and the release notes.', 11],
      ['user', 'Why is the login one blocked?', 10],
      ['assistant', 'It asked for permission to run the test suite with network access. I can show you what it wants if you like.', 10],
      ['user', 'Let me look at the diff first, then', 9],
      ['assistant', 'Sure. While you do that I will keep an eye on the', 9, { interrupted: true }],
      ['user', 'Actually, can you start a new agent to check why that test only fails on CI?', 1],
    ]
    rows.forEach(([role, text, ago, extra], i) => {
      const m: Message = { id: `${this.callId}-${i + 1}`, call_id: this.callId, role, text, time: iso(ago * MIN), final: true, interrupted: false, ...(extra ?? {}) }
      this.live.push(m)
      this.emit({ type: 'message', message: m })
      if (i === 4) {
        this.emit({ type: 'activity', id: 'act-1', label: 'Checking running agents', state: 'done' })
      }
    })
    const [sentEvent, replyEvent] = sampleEvents()
    for (const e of [sentEvent, replyEvent]) this.emit({ type: 'message', message: { ...e, call_id: this.callId, role: 'notice', final: true, interrupted: false } })
    this.emit({ type: 'activity', id: 'act-2', label: 'Looking at orchard-api', state: 'running' })
    const reply = this.put('assistant', 'Yes. I looked at the project and the test uses the system clock, so it only fails when CI runs near midnight UTC. I can propose an agent', { final: false })
    this.setState('speaking')
    this.startLevels()
    void reply
  }

  private reply(userText: string) {
    this.put('user', userText)
    this.setState('thinking')
    this.later(900, () => {
      this.emit({ type: 'activity', id: `act-${this.live.length}`, label: 'Checking running agents', state: 'running' })
    })
    this.later(1700, () => {
      this.emit({ type: 'activity', id: `act-${this.live.length - 1}`, label: 'Checking running agents', state: 'done' })
      const wantsAgent = /agent|fix|start|propose/i.test(userText)
      const full = wantsAgent
        ? 'I can do that. I have put a proposal on screen: it reads the code, finds the cause, and reports back. Nothing starts until you press Approve.'
        : 'Three agents are running. One of them, the login test fix in orchard-api, is waiting on you. The other two are busy and should finish soon.'
      const words = full.split(' ')
      const m = this.put('assistant', '', { final: false })
      this.setState('speaking')
      let i = 0
      const tick = () => {
        if (this.state !== 'speaking' || !this.live.includes(m) || m.interrupted) return
        i += 2
        m.text = words.slice(0, i).join(' ')
        m.final = i >= words.length
        this.emit({ type: 'message', message: { ...m } })
        if (!m.final) this.later(160, tick)
        else this.later(500, () => {
          if (wantsAgent) this.propose('Find out why the login test only fails on CI and report the cause.', 'orchard-api', 'D:\\Projects\\orchard-api', false)
          if (this.state === 'speaking') this.setState('listening')
        })
      }
      tick()
    })
  }

  private propose(task: string, project: string, folder: string, canEdit: boolean) {
    this.proposal = {
      id: `p-${Date.now()}`, project, folder, task, can_edit: canEdit,
      allowed_tools: canEdit ? ['Read', 'Grep', 'Edit', 'Write', 'Bash(npm test)'] : ['Read', 'Grep', 'Glob'],
      state: 'pending', error: null, agent_id: null, created_at: new Date().toISOString(),
    }
    this.emit({ type: 'proposal', proposal: this.proposal })
  }

  private validate(key: string, v: unknown): string | null {
    const f = this.groups.flatMap((g) => g.fields).find((x) => x.key === key)
    if (!f) return `Unknown setting: ${key}`
    if (f.type === 'number') {
      if (typeof v !== 'number') return `${f.label}: ${JSON.stringify(v)} is not a valid value`
      if (v < (f.min ?? -Infinity) || v > (f.max ?? Infinity)) return `${f.label} must be between ${f.min} and ${f.max}`
    }
    if (f.type === 'list' && key === 'project_roots' && Array.isArray(v) && v.some((s) => /^[a-z]:$/i.test(String(s).trim()))) {
      return `${f.label}: a whole drive is too broad. Pick a folder.`
    }
    if (f.type === 'project_rules' && Array.isArray(v) && v.some((r) => !r.folder || !String(r.folder).trim())) {
      return `${f.label}: each rule needs a folder and a list of allowed tools`
    }
    return null
  }

  private handle(m: EngineMessage) {
    switch (m.type) {
      case 'hello':
        this.hello()
        break
      case 'start_call':
        this.newCall()
        this.emit({ type: 'message', message: this.put('notice', 'Call started') })
        this.setState('listening')
        this.startLevels()
        if (this.scene !== 'quiet') {
          this.later(1800, () => { if (this.state === 'listening') this.setState('hearing') })
          this.later(4200, () => { if (this.state === 'hearing') { this.setState('listening'); this.reply('Which of my agents is waiting on me?') } })
        }
        break
      case 'end_call':
        this.reset()
        this.put('notice', 'Call ended')
        this.setState('off')
        break
      case 'send_text':
        if (this.state !== 'off' && this.state !== 'loading') this.reply(String(m.text))
        break
      case 'stop_speaking': {
        const last = [...this.live].reverse().find((x) => x.role === 'assistant')
        if (last && !last.final) {
          last.final = true
          last.interrupted = true
          this.emit({ type: 'message', message: { ...last } })
        }
        if (this.state === 'speaking') this.setState('listening')
        break
      }
      case 'approve':
      case 'reject': {
        const p = this.proposal
        if (!p || p.id !== m.id) break
        if (m.type === 'reject') {
          this.proposal = { ...p, state: 'rejected' }
          this.emit({ type: 'proposal', proposal: this.proposal })
          break
        }
        this.proposal = { ...p, state: 'starting' }
        this.emit({ type: 'proposal', proposal: this.proposal })
        this.later(1400, () => {
          const fail = /fail/i.test(p.task) && /launch/i.test(p.task)
          this.proposal = fail
            ? { ...p, state: 'failed', error: 'Could not open a terminal window for the agent.' }
            : { ...p, state: 'started', agent_id: 'a6' }
          this.emit({ type: 'proposal', proposal: this.proposal })
          if (!fail) {
            this.agents = [{ id: 'a6', name: p.task.slice(0, 40), project: p.project, folder: p.folder, kind: 'background', status: 'busy', started_at: new Date().toISOString() }, ...this.agents]
            this.emitAgents()
          }
        })
        break
      }
      case 'set': {
        const values = (m.values ?? {}) as Record<string, unknown>
        for (const [k, v] of Object.entries(values)) {
          const err = this.validate(k, v)
          if (err) {
            this.emit({ type: 'error', message: err, fatal: false })
            this.emitSettings()
            return
          }
        }
        for (const g of this.groups) for (const f of g.fields) if (f.key in values) f.value = values[f.key]
        this.emitSettings()
        break
      }
      case 'preview_voice':
        if (this.state === 'off') {
          this.setState('speaking', 'Preview')
          this.later(1800, () => this.setState('off'))
        }
        break
      case 'get_call': {
        const d = this.calls.details[String(m.id)]
        this.later(250, () => {
          if (d) this.emit({ type: 'call', ...d })
          else this.emit({ type: 'error', message: 'That call no longer exists.', fatal: false })
        })
        break
      }
      case 'delete_call':
        this.calls.summaries = this.calls.summaries.filter((c) => c.id !== m.id)
        this.emitCalls()
        break
      case 'refresh_agents':
        this.emitAgents()
        break
    }
  }
}
