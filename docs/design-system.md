# read-aloud design system

The UI of `read-aloud` is the play/stop button in the Claude Code chat. Values (sizes,
times, toast texts) live in [`hooks/register.tsx`](../hooks/register.tsx).

Screen of origin of every entry: an agent message in the chat, fullscreen
terminal.

## Decisions

| Decision | Reason |
|---|---|
| The button is at the right edge, on the blank line that Claude Code leaves above each agent text. | It costs no row and takes no width: a button beside the text narrows it and breaks wide tables. |
| One plain button for each text, the same element in every state. | A click changes the label in place. |
| Three states: `▶ read` (at rest, and after an error), `… stop` (from the click to the first sound), `■ stop` (the voice speaks). | `…` shows that the click counted while the sound is not there yet. |
| Colour from the theme: `suggestion` (blue) at rest, `warning` (yellow) while a reading prepares or speaks. No added hover or animation. | The button stands apart from the text, and the active one from the others; theme keys follow light and dark. |
| A second click on the same button right after a play or a stop does not count. A later one after play cancels `… stop` or stops `■ stop`. | A double click counts as one click: it must not undo what its first click did. |
| Play on B while A reads: A goes back to `▶ read` at once and the voice of A stops at the click. | One voice at a time. |
| One toast for each failed click; a stop that the user asked for has none. | A toast reports only what the user does not already know. |
| The keyboard stays at the prompt after a click: no `hotkey`, `action` or `autoFocus`. | The click must not take the typing away from the prompt. |
| A message that is only code still has the button; a click says that there is nothing to read. | The same button for every agent text; `read-aloud` alone decides what is speakable. |

## Patterns

- `▶` means reading, `■` means stop.
- An error text gives the cause, then the command or the place to look.
