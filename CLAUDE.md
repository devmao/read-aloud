# read-aloud

Claude Code plugin; the repo root is both the plugin and its marketplace. `SKILL.md` explains how it works, `README.md` how to use and test it.

- **Stop hook:** it runs after every reply, so `--save` uses the standard library only. Keep the imports of the voice packages inside the functions that need them.
- **Button labels and toasts:** when one changes, update `hooks/register.test.tsx`, `README.md`, `SKILL.md` and `docs/design-system.md` too.
- **Public repo:** write everything in English, with no local paths or personal data. The Italian words in the pronunciation rules (`GLUED`, `EN_WORDS`, `IT_WORDS`) are spoken output or input data: keep them.
