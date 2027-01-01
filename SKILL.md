---
name: read-aloud
description: >-
  On-demand local text-to-speech for Claude Code replies via the `read-aloud` CLI
  (Kokoro on MLX) and the play/stop button on each agent text. Use when the
  user wants a reply read aloud or translated and read, wants another voice,
  reports `read-aloud` silent or failing or the button missing, or sets it up after
  the install.
---

# read-aloud

Reads a reply the user picks, on demand only. The voice is local (Kokoro 82M on
MLX, Apple Silicon); translation is the one online step
(`claude -p --model haiku`). Commands: the docstring of
[`bin/read-aloud`](bin/read-aloud) (`read-aloud --help` prints it).

## How it works

The first three bullets describe `! read-aloud`; see "Button" for what differs.

- **Save.** A Stop hook runs `read-aloud --save`, which stores
  `last_assistant_message` under `~/.cache/read-aloud/history/<session_id>/` (50 per
  session, 30 days) and reads nothing aloud.
- **Pick.** `read-aloud [n] [lang]` takes the n-th newest reply of the session in
  `CLAUDE_CODE_SESSION_ID` (outside Claude Code: the session with the newest
  reply), makes it speakable (`clean()`: drops markdown, code blocks, URLs,
  hashes, UUIDs and ID-like tokens; reads paths as their final name), detects
  the language (wordfreq under 10 words, where langdetect is unreliable, then
  langdetect), translates when `lang` differs, and starts a
  detached worker.
- **Speak.** The worker loads the model with `HF_HUB_OFFLINE=1` (voices come
  from the same cached repo via `model.repo_id`), renders
  growing chunks (160, 240, then 450 chars) and plays them through one
  sounddevice stream while the next renders. `read-aloud stop` SIGKILLs the worker's
  process group, and the sound stops with it.
- **Pause.** Only punctuation sets a pause. Kokoro makes the pauses inside a
  piece; `render()` cuts Kokoro's silence at the piece edges (~0.25 s before,
  ~0.5 s after) and adds the pause of the piece's final punctuation
  (`PAUSES`). A piece over 510 phonemes splits at its strongest punctuation
  near the middle (`split_point()`). Keep the single stream: one `afplay` per
  chunk added ~0.7 s of silence at every chunk edge.

## Button

`▶ read`, at the right above an agent text, reads that text, in its own language. It is a mod
([`hooks/register.tsx`](hooks/register.tsx)) that loads with the plugin and runs `read-aloud --read`: text on stdin, then the same `clean()` and
synthesis in the foreground, with no history and no detached worker. A new
reading (button, `! read-aloud`, another session) stops the current one.

Limits: fullscreen terminal only; a click, no hotkey; a reload of the mod stops
the reading in progress.

The mod tests run locally with `claude plugin test .` in the plugin folder (about 1 minute) and in CI.

## Numbering

Every agent reply becomes #1. A `! read-aloud` typed by the user also gets an agent
reply (unless `respondToBashCommands` is `false`), so the reply the user just
heard is then #2. When the agent runs `read-aloud` itself mid-turn, the current
reply is unsaved and #1 is the previous one.

## Voice

`VOICES` in `bin/read-aloud` maps each language to a Kokoro voice and
`lang_code` (Italian: `if_sara`, or `im_nicola`; English: `af_heart`); the full
list is `VOICES.md` in the model repo. `SPEED` sets the pace. Kokoro gives the
first audio in ~1-2 s. A language without an entry (German) gets the English voice.

In Italian text, `italian_phonemes()` gives English words misaki English
phonemes and the rest espeak-ng Italian phonemes, in the same voice. A word is
English when wordfreq ranks it far more common in English; `EN_WORDS` and
`IT_WORDS` override the words it gets wrong. The English G2P loads spaCy only
when the text has an English word, which adds ~2-3 s before the first audio.

Punctuation inside numbers and names (`8,7`, `1.500`, `15:53`, `spec.md`)
becomes words or spaces (`GLUED`): phonemizer splits the text at every
punctuation mark, and Kokoro then pauses in the middle of the number or name.

Czech words get espeak-ng Czech phonemes, also in the Italian voice. A word is
Czech when it has a háček letter (`CS_LETTERS`), when it has á, í or ú and
wordfreq ranks it more common in Czech than in Spanish (Kvitová yes, García
no), or when wordfreq ranks it common only in Czech. All-caps tokens and words
with ć or đ (Čilić) stay Italian. ř and dʑ, which Kokoro does not know, become
`rʒ`, `rʃ` and `ʣ`. Limits: names written without diacritics (Lehecka) stay
Italian, and espeak spells `vlk` letter by letter.

## Troubleshooting

Work down the list until a reading plays or the cause is named with its log
line:

1. `~/.cache/read-aloud/worker.log` holds the exceptions of the worker and of
   `read-aloud --read`, timestamped.
   `model not in cache` → run `read-aloud --setup` (online, once, ~360 MB).
2. `read-aloud -l` finds no replies → the Stop hook did not run: check that the plugin
   is enabled in `/plugin` and that `uv` is on `PATH`, then have the user run
   `/reload-plugins` or restart.
3. The first reading after an install or an update of the plugin takes ~20 s or
   more while uv builds an environment for the new path; later ones start in ~1-2 s (~5 s with
   translation).
4. Silence with a clean log: `pgrep -fl 'read-aloud --(worker|read)'` shows whether
   a reading still runs. If it runs, the sound goes to the macOS default output
   device: check it in System Settings > Sound.
5. No button on the agent texts: the classic interface has none, so run
   `/tui fullscreen`. In fullscreen, check that the plugin is enabled and that
   Claude Code is 2.1.287 or later.

## Setup

After the install, run `read-aloud --setup` once, online: uv downloads the Python
packages and the script downloads the voice model (~360 MB). Needs `uv`.
