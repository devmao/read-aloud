# read-aloud

Claude Code plugin; the repo root is both the plugin and its marketplace. `SKILL.md` explains how it works, `README.md` how to use and test it.

- **Version:** bump `version` in `.claude-plugin/plugin.json` with every change that users must get. Without a new version, installed copies do not update.
- **Command name:** `stop()` in `bin/read-aloud` finds the running reading by `read-aloud --(worker|read)` in its command line. Start the script under its own name: through a symlink with another name, `stop` does not work.
- **Stop hook:** it runs after every reply, so `--save` uses the standard library only. Keep the imports of the voice packages inside the functions that need them.
- **Tests:** CI runs only `tests/test_read_aloud.py`. After a change in `hooks/`, run `claude plugin test .` locally (about 1 minute).
- **Button labels and toasts:** when one changes, update `hooks/register.test.tsx`, `README.md`, `SKILL.md` and `docs/design-system.md` too.
- **Public repo:** write everything in English, with no local paths or personal data. The Italian words in the pronunciation rules (`GLUED`, `EN_WORDS`, `IT_WORDS`) are spoken output or input data: keep them.
