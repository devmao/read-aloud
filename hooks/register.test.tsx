import { expect, mock, test } from 'claude-code/testing'
import type { On } from 'claude-code'
import type { Engine, MockClock } from 'claude-code/testing'

const MESSAGE = {
  plugin: 'read-aloud',
  component: 'AssistantMessage',
  surface: 'terminal',
  viewport: { columns: 100, rows: 40, isFullscreen: true },
  requestId: 'a',
  props: { text: 'I updated the branch.', isFirstOfReply: true },
} as const

const OTHER = { ...MESSAGE, requestId: 'b', props: { text: 'Second text.', isFirstOfReply: false } } as const

// each UI action while a `press` is pending costs ~0.5 s of real time: over the 5 s default
const SLOW = { timeoutMs: 30000 }

type End = { code: number | null; signal: string | null }

// fake engine and fake `read-aloud --read`: the voice starts after 1 s, the process ends after 10 s
function world(on: On, end: End | Error = { code: 0, signal: null }) {
  const clock = mock.clock(on)
  const spawns: { argv: readonly string[]; input: string | undefined }[] = []
  const toasts: { text: string; timeoutMs?: number }[] = []
  const alive = new Set<string>()

  on('ui.render', ($, e) => {
    const { Text } = $.ui.resolve(e)

    return <Text>text</Text>
  })
  on('ui.toast', (_, e) => {
    toasts.push(e)

    return { value: undefined }
  })
  on('session.end', (_, e) => ({ sessionId: e.sessionId }))
  on('process.hookEnv', () => ({ value: { CLAUDE_PLUGIN_ROOT: '/mod' } }))
  on('process.spawn', async function* (_, e, next) {
    spawns.push({ argv: e.argv, input: e.input })
    alive.add(e.input!)
    // a stop closes the stream: the engine aborts the signal, which is where the real process dies
    next.signal.addEventListener('abort', () => alive.delete(e.input!))
    try {
      await clock.sleep(1000)
      if (end instanceof Error) throw end
      yield { stream: 'stdout' as const, text: '▶\n' }
      await clock.sleep(9000)

      return { value: end }
    } finally {
      alive.delete(e.input!)
    }
  })

  return { clock, spawns, toasts, alive }
}

// `press` returns only when the reading ends: the click stays pending on the fake clock
async function click(ui: { press: (t: { key: string }) => Promise<unknown> }, clock: MockClock) {
  const pressed = ui.press({ key: 'read-aloud' })
  await clock.settle()

  return { pressed }
}

const color = async (ui: { find: ($: { type: string; text: string }) => Promise<{ props: Record<string, unknown> } | undefined> }, text: string) =>
  (await ui.find({ type: 'Text', text }))?.props.color

const label = async (ui: { find: ($: { key: string }) => Promise<{ props: Record<string, unknown> } | undefined> }) =>
  (await ui.find({ key: 'read-aloud' }))?.props.label

test('no button outside fullscreen or outside the terminal', async ($, on) => {
  world(on)

  for (const target of [
    { ...MESSAGE, viewport: { columns: 100, rows: 40, isFullscreen: false } },
    { ...MESSAGE, viewport: undefined },
    { ...MESSAGE, surface: 'desktop' },
  ] as const) {
    const ui = await $.ui.mount(target)
    expect(await ui.find({ type: 'Button' })).toBeUndefined()
    expect(await ui.find({ type: 'Text', text: 'text' })).toBeDefined()
    await ui.unmount()
  }
})

test('play, voice, natural end: the text goes to read-aloud --read', async ($, on) => {
  const { clock, spawns, toasts } = world(on)
  const ui = await $.ui.mount(MESSAGE)
  expect(await label(ui)).toBe('▶ read')
  expect(await color(ui, '▶ read')).toBe('suggestion')

  const { pressed } = await click(ui, clock)
  expect(await label(ui)).toBe('… stop')
  await clock.advance(1000)
  expect(await label(ui)).toBe('■ stop')
  expect(await color(ui, '■ stop')).toBe('warning')
  await clock.advance(9000)
  await pressed

  expect(await label(ui)).toBe('▶ read')
  expect(spawns).toEqual([{ argv: ['/mod/bin/read-aloud', '--read'], input: 'I updated the branch.' }])
  expect(toasts).toEqual([])
})

test('a second click within 400 ms does not count, a later one stops without a warning', SLOW, async ($, on) => {
  const { clock, toasts, alive, spawns } = world(on)
  const ui = await $.ui.mount(MESSAGE)
  await click(ui, clock)

  await clock.advance(399)
  await click(ui, clock)
  expect(await label(ui)).toBe('… stop')
  expect(alive.size).toBe(1)

  await clock.advance(1)
  await click(ui, clock)
  expect(await label(ui)).toBe('▶ read')

  await clock.advance(1000)
  expect(alive.size).toBe(0)
  expect(spawns).toHaveLength(1)
  expect(toasts).toEqual([])
})

test('a click on the speaking button stops the reading', SLOW, async ($, on) => {
  const { clock, toasts, alive } = world(on)
  const ui = await $.ui.mount(MESSAGE)
  await click(ui, clock)
  await clock.advance(2000)

  await click(ui, clock)
  expect(await label(ui)).toBe('▶ read')
  await clock.advance(1000)
  expect(alive.size).toBe(0)
  expect(toasts).toEqual([])
})

test('a double click on stop does not start the reading again, a later click does', SLOW, async ($, on) => {
  const { clock, alive, spawns } = world(on)
  const ui = await $.ui.mount(MESSAGE)
  await click(ui, clock)
  await clock.advance(2000)
  await click(ui, clock)

  await clock.advance(399)
  await click(ui, clock)
  expect(await label(ui)).toBe('▶ read')
  expect(spawns).toHaveLength(1)
  expect(alive.size).toBe(0)

  await clock.advance(1)
  await click(ui, clock)
  expect(await label(ui)).toBe('… stop')
  expect(spawns).toHaveLength(2)
  expect(alive.size).toBe(1)
})

test('two clicks with no wait between them start one reading', async ($, on) => {
  const { clock, spawns } = world(on)
  const ui = await $.ui.mount(MESSAGE)

  const both = [ui.press({ key: 'read-aloud' }), ui.press({ key: 'read-aloud' })]
  await clock.settle()
  expect(spawns).toHaveLength(1)
  expect(await label(ui)).toBe('… stop')
  await clock.advance(10000)
  await Promise.all(both)
})

test('play on B while A reads: A goes back at once and only B stays', SLOW, async ($, on) => {
  const { clock, toasts, alive } = world(on)
  const a = await $.ui.mount(MESSAGE)
  const b = await $.ui.mount(OTHER)
  await click(a, clock)
  await clock.advance(2000)

  await click(b, clock)
  expect(await label(a)).toBe('▶ read')
  expect(await label(b)).toBe('… stop')
  expect([...alive]).toEqual(['Second text.'])

  // the end of A does not touch B
  await clock.advance(8000)
  expect(await label(b)).toBe('■ stop')
  expect([...alive]).toEqual(['Second text.'])
  await clock.advance(2000)
  expect(await label(b)).toBe('▶ read')
  expect(toasts).toEqual([])
})

const ENDS: [string, End | Error, { text: string; timeoutMs?: number }[]][] = [
  ['exit 3', { code: 3, signal: null }, [{ text: 'Nothing to read: code, links and IDs are skipped.' }]],
  ['exit 4', { code: 4, signal: null }, [{ text: 'Model not downloaded. Run: ! read-aloud --setup', timeoutMs: 8000 }]],
  ['exit 5', { code: 5, signal: null }, [{ text: 'Reading failed. Details: ~/.cache/read-aloud/worker.log', timeoutMs: 8000 }]],
  ['exit 127', { code: 127, signal: null }, [{ text: 'Cannot start read-aloud. Check that read-aloud and uv are installed.', timeoutMs: 8000 }]],
  ['a spawn that fails', new Error('ENOENT'), [{ text: 'Cannot start read-aloud. Check that read-aloud and uv are installed.', timeoutMs: 8000 }]],
  ['exit 137', { code: 137, signal: null }, []],
  ['exit 143', { code: 143, signal: null }, []],
  ['a signal', { code: null, signal: 'SIGKILL' }, []],
]

for (const [name, end, warnings] of ENDS) {
  test(`${name}: the button goes back, with its warning if any`, async ($, on) => {
    const { clock, toasts } = world(on, end)
    const ui = await $.ui.mount(MESSAGE)
    const { pressed } = await click(ui, clock)
    await clock.advance(10000)
    await pressed

    expect(await label(ui)).toBe('▶ read')
    expect(toasts.map(({ text, timeoutMs }) => (timeoutMs ? { text, timeoutMs } : { text }))).toEqual(warnings)
  })
}

test('session.end stops the reading', SLOW, async ($, on) => {
  const { clock, toasts, alive } = world(on)
  const ui = await $.ui.mount(MESSAGE)
  await click(ui, clock)
  await clock.advance(2000)

  await $.session.end({ reason: 'clear', sessionId: 's', resume: { id: 's' } })
  await clock.advance(1000)
  expect(alive.size).toBe(0)
  expect(toasts).toEqual([])
})
