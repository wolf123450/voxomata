# Claude Voice

A hands-free voice conversation with Claude on Windows, and a way to keep track of your projects and Claude
Code agents by talking. Press Start once and talk. The app waits for you to finish a thought, answers aloud,
and stops when you speak over it.

## Run

Double-click `Claude Voice.cmd`.

First-time setup needs `uv`, Node, Rust, an NVIDIA GPU, and the Claude Code CLI installed and signed in:

```powershell
uv sync
```

```powershell
uv run python setup_models.py
```

```powershell
npm --prefix app install
```

```powershell
npm --prefix app run tauri build -- --no-bundle
```

Run the last command again after a change in `app/`. Changes in `voice/` and `bridge/` need only a restart.

## What you can ask

- "What's going on?" gives a rundown: agents that need you first, then the ones working.
- "What is the one in *project* doing?", "Which projects did I touch recently?"
- "What does the readme in *project* say about…?"
- "Use a British male voice", "talk a bit faster", "give me more time before you reply."
- "Have an agent look into…" makes a proposal. See below.

Projects are **active** (a session is working or waiting for you), **recent** (last 14 days), **older**, or
**archived** (over a year). Both limits are settings.

## Starting agents

Claude cannot start an agent. It can only propose one. The app then says which project it is for and whether it
can make changes, and starts it only if:

- your very next answer is a clear yes ("Yes, go ahead"), or
- you press **Approve and start**.

Agents are read-only unless the project is listed in **Settings > Agents**. Their tools are limited to the ones
listed there, inside that project's folder. Your own Claude Code settings, hooks, MCP servers and CLAUDE.md are
not loaded for them. A folder that Claude has never been opened in is refused until you open it once.

Agents appear in `claude agents`. Claude is not told when one finishes, so ask.

## Privacy

| Part | Uses | Runs |
| --- | --- | --- |
| Is someone speaking? | Silero VAD | locally |
| Was that a finished thought? | Smart Turn v3.2 | locally |
| Speech to text | Whisper large-v3-turbo | locally, on the GPU |
| Text to speech | Kokoro 82M | locally, on the GPU |
| Conversation | `claude -p` with your CLI login | Anthropic |

Audio never leaves the PC. The transcribed text goes to Claude, and so does whatever Claude looks up to answer
you: project names, agent activity and file contents.

**Settings > Projects** has hidden folders, which are never listed, read or spoken, and private file patterns
such as `.env`, which neither Claude nor its agents can read.

Past calls are in `data/calls`, and logs in `logs/`. Both stay on this PC. Claude Code also keeps its own history
of each call.

## Development

`docs/CONTRACT.md` describes how `app/` (window), `voice/` (engine) and `bridge/` (tools) fit together. To add a
setting, add it to `voice/config.py`. The settings page picks it up.

```powershell
uv run pytest
```

```powershell
npm --prefix app test
```

`uv run python -m tests.live_check` holds a short spoken conversation with the real models and the real Claude,
with a synthetic voice as the user. It does not use the microphone, but it does use your Claude plan.

`logs/voice.log` shows for each turn how long the app waited, whether you sounded finished, and how fast the
reply was.

`server.py` is the earlier `ping` test for the Claude desktop app's voice mode, which cannot see local tools.
