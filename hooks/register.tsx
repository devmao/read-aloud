import type { EngineInterface, HookStream, ProcessSpawnChunk, ProcessSpawnResult, Register } from 'claude-code'

type Reading = {
  id: string
  isSpeaking: boolean
  stream?: HookStream<ProcessSpawnChunk, ProcessSpawnResult>
}

const FAILED = 'Cannot start read-aloud. Check that read-aloud and uv are installed.'
// exit codes of `read-aloud --read` that have their own warning
const WARNINGS: Record<number, [string, number?]> = {
  3: ['Nothing to read: code, links and IDs are skipped.'],
  4: ['Model not downloaded. Run: ! read-aloud --setup', 8000],
  5: ['Reading failed. Details: ~/.cache/read-aloud/worker.log', 8000],
}
// 137: another reading or `read-aloud stop`; 143: SIGTERM
const SILENT = [0, 137, 143]
// a double click counts as one click: it must not undo what the first one did
const DOUBLE_CLICK_MS = 400

// one reading per session: a reading that is no longer `current` leaves the state alone and does not warn
let current: Reading | null = null
// the last click that counted
let lastClick: { id: string; at: number } | undefined

const stop = () => {
  const reading = current
  current = null
  // return() closes the process (SIGTERM); the result is not needed
  void reading?.stream?.return(undefined as never).catch(() => {})
}

const play = async ($: EngineInterface, reading: Reading, text: string) => {
  let warning: [string, number?] | undefined
  try {
    const { CLAUDE_PLUGIN_ROOT } = await $.process.hookEnv()
    if (current !== reading) return
    reading.stream = $.process.spawn({ argv: [`${CLAUDE_PLUGIN_ROOT}/bin/read-aloud`, '--read'], input: text })
    let piece = await reading.stream.next()
    while (!piece.done) {
      if (current !== reading) return
      // `▶` on stdout: the first sound starts
      if (!reading.isSpeaking && piece.value.stream === 'stdout' && piece.value.text.includes('▶')) {
        reading.isSpeaking = true
        $.ui.invalidate('ui.render')
      }
      piece = await reading.stream.next()
    }
    if (current !== reading) return
    const { code, signal } = piece.value
    if (signal === null && !SILENT.includes(code!)) warning = WARNINGS[code!] ?? [FAILED, 8000]
  } catch {
    if (current !== reading) return
    warning = [FAILED, 8000]
  }
  current = null
  $.ui.invalidate('ui.render')
  if (warning) $.ui.toast(warning[0], { timeoutMs: warning[1] })
}

export const register: Register = on => {
  on('ui.render', { component: 'AssistantMessage' }, async ($, e, next) => {
    if (e.surface !== 'terminal' || e.viewport?.isFullscreen !== true) return next(e)

    const { Box, Button, Text } = $.ui.resolve(e)
    const mine = current?.id === e.requestId ? current : null
    const label = mine ? (mine.isSpeaking ? '■ stop' : '… stop') : '▶ read'

    return (
      <Box flexDirection="column">
        {await next(e)}
        {/* on the blank line above the text: adds no rows and does not narrow tables */}
        <Box position="absolute" top={0} right={0}>
          <Button
            key="read-aloud"
            plain
            label={label}
            onPress={async () => {
              const at = await $.clock.now()
              // no await from here: a second click already finds `lastClick` and the new reading
              if (lastClick?.id === e.requestId && at - lastClick.at < DOUBLE_CLICK_MS) return
              lastClick = { id: e.requestId, at }
              if (current?.id === e.requestId) {
                stop()
              } else {
                stop()
                current = { id: e.requestId, isSpeaking: false }
                void play($, current, e.props.text)
              }
              $.ui.invalidate('ui.render')
            }}
          >
            <Text color={mine ? 'warning' : 'suggestion'}>{label}</Text>
          </Button>
        </Box>
      </Box>
    )
  })

  // on /clear the module and the process stay alive, but the button goes away
  on('session.end', ($, e, next) => {
    stop()

    return next(e)
  })
}
