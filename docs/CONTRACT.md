# How the pieces fit together

```
app/     Tauri 2 + Vue. The window. Starts the engine and talks to it.
voice/   Python engine. Microphone, speech models, the Claude conversation, settings, call history.
bridge/  Python tools Claude can use in a call: projects, files, the screen, and starting and talking to sessions.
```

- `app/` starts `.venv\Scripts\python.exe -u -m voice.engine` (`.venv/bin/python` on a Mac) in the repository root and exchanges one JSON
  object per line over stdin and stdout (UTF-8). stderr is log text. When stdin closes, the engine ends.
- The engine starts `claude -p` with web search and two MCP servers: `bridge.server`, and `voice.tools` for the voice settings.
- `voice/claude_cli.py` finds `claude` and makes the environment for every Claude process, with the provider or gateway from the
  user's Claude settings. `voice/platforms.py` says what each system can do. `voice/backends.py` has the speech engines.
- The engine also imports `bridge` directly, for the agents list and to notice what sessions say.

## Engine to app

Every object has `type`. Ignore unknown types and fields.

| type | fields |
| --- | --- |
| `status` | `state`: `loading`, `off`, `listening`, `hearing`, `thinking`, `speaking`. `detail`: optional text |
| `level` | `mic`: 0 to 1. About 15 per second, only during a call |
| `message` | `message`: a Message. The same `id` again replaces the earlier one (replies stream this way) |
| `activity` | `id`, `label` ("Checking running agents"), `state`: `running`, `done`, `failed` |
| `agents` | `items`: Agent list, `updated_at`, `error`: text or null |
| `events` | `items`: Event list, oldest first. Sent after `hello` and `clear_updates` |
| `event` | `event`: a new Event |
| `memory` | `notes`: `{id, text, time}`, `feedback`: `{about, comments, time}`, oldest first. `error`: text or null. Sent after `hello` and every change |
| `settings` | `groups`: see `Config.describe()` in `voice/config.py` |
| `calls` | `items`: `{id, started_at, title, message_count}`, newest first |
| `call` | `id`, `started_at`, `messages`. Answer to `get_call` |
| `session` | `id`, `items`: Item list, oldest first, `more`: earlier ones exist, `started_here`: it takes text as an answer, `can_send`. Answer to `open_session`. Replaces what was shown. Can come again |
| `session_items` | `id`, `items`, `older`: they belong in front, `more`. An Item with a known `id` replaces that one |
| `session_problem` | `id`, `error`. That session cannot be read |
| `session_sent` | `id`, `error`: text or null. Answer to `send_to_session`, after up to two minutes |
| `error` | `message`, `fatal`: true if the engine cannot go on |

**Message:** `{id, call_id, role, text, time, final, interrupted}`. `role`: `user`, `assistant`, `notice`, `error`.
A `notice` made from an Event also has its `kind` and `title`.

**Item:** `{id, role, text, time}`. `role`: `user`, `assistant`, `note`, `error`, `tool`. A `tool` also has `state` (`running`,
`done`, `failed`, `stopped`), `name`, `about`, `input`, `output`, and maybe `questions` (`{question, options}`) or `plan`.
`text` and `plan` are Markdown from a session, so they are untrusted.

**Event:** `{id, kind, title, text, time, agent_id}`. `agent_id` can be null or missing. `kind`: `sent` (done because the user asked; `text` is exactly what was sent),
`reply`, `blocked`, `finished`, `failed`, `memory` (a note was saved, changed or forgotten in a call). `text` can be long and can come from other sessions. Stored in
`data/updates.json`, newest 200.

**Agent:** `{id, name, project, folder, kind, status, started_at}`. `kind`: `interactive`, `background`.
`status`: `busy`, `idle`, `blocked`, `unknown`, and `done` or `failed` for agents this app started in the last day.

Times are ISO 8601 with offset.

A settings field is `{key, label, type, help, value, default, applies, ...}`:

| type | extra |
| --- | --- |
| `bool` | |
| `number` | `min`, `max`, `step`, optional `unit` |
| `text` | optional `multiline` |
| `choice` | `options`: `{value, label}`. `value` may be null. `custom: true` means that the user can also type a value |
| `list` | strings. `folders: true` means offer a folder picker |

Settings that do nothing on the current system are left out.

`applies: "next_call"` means a running call keeps the old value. Say so in the app.

## App to engine

| type | fields | effect |
| --- | --- | --- |
| `hello` | | Engine sends `status`, `settings`, `calls`, `events`, `agents` and the current call's messages |
| `start_call`, `end_call` | | |
| `send_text` | `text` | Typed instead of spoken. Needs a call |
| `stop_speaking` | | Stops the current reply |
| `clear_updates` | `ids` | Removes these Events for good |
| `set` | `values`: `{key: value}` | Engine saves and answers with `settings`, or `error` and the unchanged `settings` |
| `save_note` | `text`, optional `id` | Adds a note, or changes that one. Engine answers with `memory`, or `error` |
| `delete_notes` | `ids` | Engine answers with `memory` |
| `drop_feedback` | `about` | Discards that list. Engine answers with `memory` |
| `preview_voice` | | Speaks a sample with the current voice settings |
| `get_call`, `delete_call` | `id` | |
| `open_session` | `id` of an Agent | Engine answers with `session` or `session_problem`, then sends what is new. One session at a time |
| `close_session` | | |
| `older_items` | `id` | Engine answers with `session_items` |
| `send_to_session` | `id`, `text` | Needs no call. Engine answers with `session_sent` |
| `refresh_agents` | | The engine also refreshes by itself |

## bridge, as used by the engine

```python
from bridge import actions, agents, projects, records

projects.list_projects(config) -> list[Project]      # name, folder, group, last_activity
agents.list_agents(config) -> list[dict]             # the Agent shape above. Raises BridgeError
agents.watch_list(config) -> list[dict]              # all of them, fresh, with private `_` fields
records.every() -> list[dict]                        # what the tools did, oldest first
records.followed() -> dict[str, dict]                # sessions started here that are still in the background
actions.check_started(config, live) -> list[dict]    # what those said since the last call: {record, text, status}
actions.check_replies(config) -> list[dict]          # answers to messages for other sessions
actions.open_in_desktop(config, agent)               # when a desktop session has finished
```

## How Claude acts

Three tools act at once, without asking the user: `start_session`, `send_to_session` and `open_in_desktop`. Each leaves a
record in `data/actions/`, because the MCP server is a separate process. The engine turns every record into an Event.

`take_screenshot` (`bridge/screen.py`) leaves a record too, with the window's title as `target` and no picture.
`start_session` and `send_to_session` take an optional `screenshot` argument. Then the bridge takes a picture without its own
record, saves it in `<session folder>/.claude/voice-screenshots/` and adds its path to the message. The `start` or `message`
record holds what the picture shows in `screenshot`, or `""`.

**Record:** `{id, kind, state, error, project, folder, target, agent_id, session, text, created_at, ...}`. `kind`:
`start`, `message`, `desktop`, `screenshot`. `state`: `starting`, `started`, `failed`.

| Action | How |
| --- | --- |
| Start a session | `claude --bg --name … -- "[tag] words"` in the project folder. No option changes its permissions. `--model` only if one is set |
| Answer a waiting session that was started here | `claude stop <id>`, wait until its process is gone, then `claude --bg --resume <session> -- "[tag] words"`. It keeps its id and options, and the words count as the user's own |
| Talk to any other session, or a working one | The `SendMessage` tool, called by a one-off `claude -p`. What it sent is compared with the user's words |
| Open in the desktop app | Stop it, then `claude --desktop --resume <session>` in a hidden console, because it needs a terminal |

Feedback is the exception to "the user's words": Claude collects comments in the call and sends one summary after the user
confirms it, with `feedback` set to the name of the list. The tag then tells the session to treat it as observations and wait
for a go-ahead. The record has `feedback` as well. Collecting and confirming are only instructions in `voice/brain.py`, not checks in code.

Resuming a session that still runs makes Claude Code start a copy. The app stops that copy and reports the problem.
A session that was moved to the desktop app is not listed, and cannot get messages, until the user types there.

## Providers

A Claude process gets the environment of the engine, without what a surrounding Claude Code session left in it. Added to that
are the provider's variables from the `env` block of the user's Claude settings, because the conversation and the delivery of
messages run with `--setting-sources ""`. A key helper and `modelOverrides` go to those two in `data/provider-settings.json`
with `--settings`. `redact()` takes keys out of everything that is logged or shown.

With a gateway or key, Claude Code tries a wrong key or a missing network again for minutes. `Brain` reports it after a few seconds.

## On a Mac

There are no screenshots and no "open in the desktop app": the tools, arguments, instructions and settings for them are left
out. Speech recognition is MLX Whisper, which has no beam search, hotwords or voice filter. The words go into its prompt, and
`speech_only()` removes silence with Silero VAD first. All MLX work runs on one thread, because MLX arrays belong to a thread.
The engine is the leader of a process group, which the app ends when it stops the engine.

A speech server on another computer would be a new class in `voice/backends.py`, with a line in `RECOGNIZERS` or `SPEAKERS`.

## Memory

`voice/memory.py` keeps notes and unsent feedback in `data/memory.json`. Three processes change it, so each change takes a
lock: `voice.tools` (`remember`, `forget`, `keep_feedback`), `bridge` (drops a list once it was sent) and the engine (the
settings page). The engine compares the file with what it last saw, and turns changes made in a call into Events. A damaged
file is reported and never overwritten. Notes go into the system prompt. Windows limits a command line to about 32,000
characters, so all notes together may have 10,000. Of unsent feedback only the names are in the prompt; `list_memory` has the
comments.

## The open session

`voice/sessions.py` has one thread that opens a session and looks for new lines every second. `bridge/session_view.py` reads the
transcript backwards in blocks, because a transcript can have hundreds of megabytes, mostly log records. It remembers the
tools it has seen, so that a result that comes later changes the right Item. Nothing of this goes to Claude.

## Updates

`app/src-tauri/src/update.rs` updates an unpacked release. The engine has no part in it, so an update can repair an engine that
does not start. The page calls `update_status`, `update_check`, `update_prepare`, `update_cancel` and `update_install`, and gets
every change as the event `update-status`. `stores/appUpdate.ts` decides when to check.

- A release counts if its tag is a higher `vX.Y.Z` and it has `Voxomata-X.Y.Z-windows-x64.zip` or `-mac-arm64.zip` with a SHA-256
  digest. Pre-releases count, drafts do not. `scripts/package.py` makes these names.
- The new version gets its own `.venv` in `.update/new`, so the running one is not touched. `setup_models.py` runs from there with
  `VOXOMATA_MODELS` set to the models in use. A model that changes needs a new file name, because the old version still uses the old one.
- To install, the engine stops, and everything in `.update/new` changes places with the same names in the folder. Other files stay.
  A file that a new version no longer has stays as well, if it was at the top level.

## What sessions say

What a started session says comes from its transcript: the text that ends each turn. Its status then decides whether
that is a question (`blocked`), a report (`done`), a problem (`failed`) or a reply.
