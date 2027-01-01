# read-aloud

A Claude Code plugin that reads Claude's replies aloud, only when you ask. The voice runs on your Mac ([Kokoro](https://huggingface.co/hexgrad/Kokoro-82M) on MLX). It skips what makes no sense to a listener: code blocks, links, hashes and IDs.

https://github.com/user-attachments/assets/a2614f35-761b-4ebc-87a3-020f9f8c54d4

*Rebuilt from a real session; waits are shortened. The voices are the plugin's own output.*

## Requirements

- A Mac with Apple Silicon
- Claude Code 2.1.287 or later
- [`uv`](https://docs.astral.sh/uv/) on your `PATH`
- Disk space for the Python packages and the voice model (~360 MB for the model)

## Install

In Claude Code:

```
/plugin marketplace add devmao/read-aloud
/plugin install read-aloud@devmao
```

Then ask Claude: "set up read-aloud". It runs `read-aloud --setup`, which downloads the packages and the model once.

## Use

**Button.** In the fullscreen terminal (`/tui fullscreen`), click `▶ read` above a reply. Click `■ stop` to stop.

**Command.** Ask Claude, for example "read your last reply aloud in Italian", or type:

| Command | Result |
|---|---|
| `! read-aloud` | Reads the latest reply |
| `! read-aloud 3` | Reads the third-newest reply |
| `! read-aloud 2 en` | Reads the second-newest reply, translated into English |
| `! read-aloud -l` | Lists the latest replies |
| `! read-aloud stop` | Stops the reading |

Voices: English, Italian, French, Spanish and Portuguese. Other languages get the English voice. Italian text has extra rules for English and Czech words.

The first reading after an install or an update is slow, because `uv` builds an environment for the new version. Later readings start in about 1-2 seconds.

## Privacy

- The speech is made on your Mac. Nothing is sent over the network to read a reply.
- A translation sends the reply to Claude (`claude -p --model haiku`) and uses your Claude account.
- A hook saves the last 50 replies of each session as plain text in `~/.cache/read-aloud/history/`, so that the command can find them. Only your macOS user can open the folder. The hook deletes a session 30 days after its last reply; delete the folder to remove everything at once.

## Problems

Errors go to `~/.cache/read-aloud/worker.log`. You can also ask Claude why read-aloud is silent: the plugin includes a troubleshooting skill.

## Development

```bash
python3 -I -B tests/test_read_aloud.py
claude plugin test .
claude plugin validate .
```

## License

[MIT](LICENSE)
