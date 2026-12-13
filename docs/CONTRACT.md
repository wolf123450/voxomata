# How the pieces fit together

```
app/     Tauri 2 + Vue. The window. Starts the engine and talks to it.
voice/   Python engine. Microphone, speech models, the Claude conversation, settings, call history.
bridge/  Python tools Claude can use in a call: projects, running agents, reading files, proposing agents.
```

- `app/` starts `.venv\Scripts\python.exe -u -m voice.engine` in the repository root and exchanges one JSON
  object per line over stdin and stdout (UTF-8). stderr is log text. When stdin closes, the engine ends.
- The engine starts `claude -p` with `bridge.server` as its only MCP server.
- The engine also imports `bridge` directly for the agents panel and to launch approved agents.

## Engine to app

Every object has `type`. Ignore unknown types and fields.

| type | fields |
| --- | --- |
| `status` | `state`: `loading`, `off`, `listening`, `hearing`, `thinking`, `speaking`. `detail`: optional text |
| `level` | `mic`: 0 to 1. About 15 per second, only during a call |
| `message` | `message`: a Message. The same `id` again replaces the earlier one (replies stream this way) |
| `activity` | `id`, `label` ("Checking running agents"), `state`: `running`, `done`, `failed` |
| `agents` | `items`: Agent list, `updated_at`, `error`: text or null |
| `proposal` | `proposal`: a Proposal. The same `id` again replaces the earlier one |
| `events` | `items`: Event list, oldest first. Sent after `hello` |
| `event` | `event`: a new Event |
| `settings` | `groups`: see `Config.describe()` in `voice/config.py` |
| `calls` | `items`: `{id, started_at, title, message_count}`, newest first |
| `call` | `id`, `started_at`, `messages`. Answer to `get_call` |
| `error` | `message`, `fatal`: true if the engine cannot go on |

**Message:** `{id, call_id, role, text, time, final, interrupted}`. `role`: `user`, `assistant`, `notice`, `error`.
A `notice` made from an Event also has its `kind` and `title`.

**Event:** `{id, kind, title, text, time}`. `kind`: `sent` (done because the user asked), `reply`, `blocked`, `finished`,
`failed`. `text` can be long and comes from other sessions.

**Agent:** `{id, name, project, folder, kind, status, started_at}`. `kind`: `interactive`, `background`.
`status`: `busy`, `idle`, `blocked`, `unknown`, and `done` or `failed` for agents this app started in the last day.

**Proposal:** `{id, kind, target, project, folder, task, can_edit, allowed_tools, state, error, agent_id, created_at}`.
`state`: `pending`, `starting`, `started`, `rejected`, `replaced`, `failed`. `kind`: `agent`, or `message`: `task` is then
the text for the open session named `target`, and `started` means it is in that session's inbox.

Times are ISO 8601 with offset.

A settings field is `{key, label, type, help, value, default, applies, ...}`:

| type | extra |
| --- | --- |
| `bool` | |
| `number` | `min`, `max`, `step`, optional `unit` |
| `text` | optional `multiline` |
| `choice` | `options`: `{value, label}`. `value` may be null |
| `list` | strings. `folders: true` means offer a folder picker |
| `project_rules` | `[{folder, allowed_tools: [string]}]` |

`applies: "next_call"` means a running call keeps the old value. Say so in the app.

## App to engine

| type | fields | effect |
| --- | --- | --- |
| `hello` | | Engine sends `status`, `settings`, `calls`, `agents`, any pending `proposal` and the current call's messages |
| `start_call`, `end_call` | | |
| `send_text` | `text` | Typed instead of spoken. Needs a call |
| `stop_speaking` | | Stops the current reply |
| `approve`, `reject` | `id` | Answer a proposal |
| `set` | `values`: `{key: value}` | Engine saves and answers with `settings`, or `error` and the unchanged `settings` |
| `preview_voice` | | Speaks a sample with the current voice settings |
| `get_call`, `delete_call` | `id` | |
| `refresh_agents` | | The engine also refreshes by itself |

## bridge, as used by the engine

```python
from bridge import agents, projects

projects.list_projects(config) -> list[Project]      # name, folder, group, last_activity
agents.list_agents(config) -> list[dict]             # the Agent shape above. Raises BridgeError
agents.pending() -> dict | None                      # the Proposal shape above
agents.set_state(proposal_id, state, error=None, agent_id=None) -> dict
agents.launch(config, proposal_id) -> dict           # starts it, returns the updated Proposal. Blocking
```

Proposals are files in `data/proposals/`, because the MCP server is a separate process. A new proposal
marks an earlier pending one `replaced`.

**Claude has no tool that starts an agent or sends a message.** It can only propose. The engine acts after the user
says a clear yes or clicks Approve. It reads a message aloud in full first.
