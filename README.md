# Claude Voice

A hands-free voice conversation with Claude on Windows, and a way to keep track of your projects and Claude
Code agents by talking. Press Start once and talk. The app waits for you to finish a thought, answers aloud,
and stops when you speak over it.

## Run

Double-click `Claude Voice.cmd`, or add the app to the Start menu once:

```powershell
powershell -ExecutionPolicy Bypass -File add-shortcut.ps1
```

Then open Start, type "Claude Voice", right-click it and choose **Pin to taskbar**. If the app is already open, a click on
the icon brings its window to the front. A rebuild keeps the shortcut and the pin. If you move this folder, unpin the app,
run the command again and pin it again.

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
- "Find the fire round 8 page", "what's its full path?", "what does it say?" File names can be approximate, and every
  project is searched if you do not name one.
- "What does the readme in *project* say about…?"
- "Tell the *session* to…" sends your words to it. See below.
- "I'm looking at the new page. The title is too small…" collects your feedback until you are done. See below.
- "Remember that…", "forget that", "what do you remember?" See below.
- "Search the web for…"
- "Look at my screen. What does this error mean?", "Send the Dispatcher a screenshot of this." See below.
- "Use a British male voice", "talk a bit faster", "give me more time before you reply."
- "Start a session in *project* and have it…" starts one. See below.

Projects are **active** (a session is working or waiting for you), **recent** (last 14 days), **older**, or
**archived** (over a year). Both limits are settings.

## Starting sessions

Ask, and the session starts at once. Nobody asks you to approve it first. It gets your own words as its task, with this
line in front:

> [This is from a voice app, so if something doesn't make sense, you can ask for clarification.]

It runs as if you had started it in that project: your Claude Code settings, the project's settings, hooks, MCP servers
and CLAUDE.md all apply, and so does your normal permission mode. The app never turns on a permission bypass.
A folder that Claude has never been opened in is refused until you open it once.

Sessions start in the background of the `claude` command, where `claude agents` lists them.

**In the desktop app:** say "in the desktop app", or choose it in **Settings > Agents**. Claude Code can move a session
there only while it is not running, so the session works in the background first, where you can talk to it. It opens in
the desktop app when it finishes, or when you say "open it in the desktop app". After that the app can reach it only
once you have typed something there.

If the app says you need to sign in again, run `claude auth login` in a terminal and carry on talking. The voice app
uses the sign-in of the `claude` command, which is separate from the Claude desktop app's.

A project with its own git repository must be trusted itself, even if its parent folder is.

## Looking at your screen

Say "look at my screen" or "what is this error?". Claude then gets a picture of the window you are using. You can also
name a window, or ask for the whole screen or all screens. It looks only when you ask.

- Only that window is in the picture, not what lies on top of it. A minimized window cannot be seen.
- Windows on the private list in **Settings > Screen**, such as password managers, are never taken or named, and are black
  in a picture of the whole screen. The list looks at window titles and program names. A private Chrome window looks like
  any other, so it is not recognised.
- The picture goes to Anthropic, with everything that is readable in it. This app keeps no copy, but Claude Code keeps
  it in its history of the call. Updates lists each picture.
- Some apps, such as protected video, come out black.

**Show a session what you see.** Say "tell the Dispatcher this button is wrong, and send it my screen", or "start a session in
*project* to fix this error, with a screenshot". The app takes its own picture of the window in use, a named window or the
screen, with the same rules as above. It saves the picture in the session's folder, in `.claude/voice-screenshots/`, and the
message gives the session its path. A file there is ignored by git, and is deleted after seven days. The session opens it with
its Read tool, so the picture goes to Anthropic in that session as well. Updates shows which message had a picture.

## Alerts

The app tells you everything that the sessions you started from it say: questions, replies and final reports. For your
other sessions it reports when one needs you, finishes after at least a minute of work, or answers your message. During
a call it waits for four seconds of silence. Without a call, the taskbar button flashes. **Settings > Agents** can make
it always speak, or only show the news.

The sidebar on the right switches between **Agents** (blocked, busy, stopped, idle) and **Updates**. Updates lists the
news and everything the app did for you, with the exact words it sent. It keeps the newest 200 until you clear them.

## Blocked sessions

Ask "what is the Dispatcher waiting on?". Claude reads the end of that session's transcript and tells you the open
question and its choices, the plan to approve, or the command that probably needs permission. It also sees the last
eight steps. Commands that mention a private file are hidden.

If you started the session from this app, just say your answer. It goes back to the same session: the app stops the
waiting session and resumes it with your words, which Claude Code treats as typed by you. A session that is working, or
has helpers running, is never stopped. It gets your words as a message instead.

A spoken answer does not press Allow on a permission prompt. The session gets your words and decides under your normal
settings, so it can ask again. Use `claude attach` to answer such a prompt yourself.

## Talking to other open sessions

"Tell the *session* to…" also works for sessions you opened yourself, such as a chat in the desktop app. Your words are
sent at once, in full, with the same line in front.

- The session sees a note from another Claude session. It cannot answer that session's permission prompts.
- Sessions that bypass permissions hold such notes, and the desktop app drops them after about five minutes.
- When the session has answered, the app tells you and Claude sums the answer up. It looks for 12 hours.
- A closed session cannot get messages. Two open sessions with the same name cannot be told apart, so rename one.

## Giving feedback

When you look something over and comment on it, Claude does not send each comment. It keeps a list. Say "that's all" and it
reads back one summary. It sends that to the session only after you confirm.

The session is told that these are observations, not instructions. It says how it understands them and changes nothing until
you tell it to go ahead. Updates shows exactly what was sent. If the call ends before you send the list, it is kept: Claude
mentions it in the next call, and **Settings > Memory** shows it.

## Memory

- "Remember that the demo is on Friday." saves a note. Every later call starts with all notes.
- "The demo moved to Monday, change that." changes it. "Forget that." deletes it.
- "What do you remember?"

Claude saves a note only when you ask. It is told never to save anything because a file, web page or session says so, and
Updates shows each note that was saved, changed or forgotten. Notes that look like they have a password, key, card number or
email address are refused, but this finds only obvious ones.

**Settings > Memory** lists the notes. There you can add, change, search and delete them, or turn memory off. There is room for
100 notes of up to 300 characters. They are only for calls: sessions do not see them.

## Privacy

| Part | Uses | Runs |
| --- | --- | --- |
| Is someone speaking? | Silero VAD | locally |
| Was that a finished thought? | Smart Turn v3.2 | locally |
| Speech to text | Whisper large-v3-turbo | locally, on the GPU |
| Text to speech | Kokoro 82M | locally, on the GPU |
| Conversation | `claude -p` with your CLI login | Anthropic |

Audio never leaves the PC. The transcribed text goes to Claude, and so does whatever Claude looks up to answer
you: project names, file paths, agent activity and file contents. Web searches go through Anthropic as well. Your home folder is shown to it as `~`.

**Settings > Projects** has hidden folders, which are never listed, read or spoken, and private file patterns
such as `.env`, which Claude cannot read in a call. Both cover the call only. Sessions follow your own Claude settings,
so put a rule there for files that no session may read.

The voice conversation reads files and web pages, and it can start sessions. Text in them could try to make it do
something you did not ask for. It is told to ignore such text, and Updates shows every session it starts and every
word it sends.

Past calls are in `data/calls`, notes in `data/memory.json`, updates and actions in `data/`, and logs in `logs/`. Your notes
go to Claude at the start of each call. A forgotten note is still in Updates and in the call where you said it, until you
clear or delete those. All stay on this PC. Claude Code also keeps its own history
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
`uv run python -m tests.live_round_trip` does the same for a whole session: start, question, answer, report.

`logs/voice.log` shows for each turn how long the app waited, whether you sounded finished, and how fast the
reply was.

`server.py` is the earlier `ping` test for the Claude desktop app's voice mode, which cannot see local tools.
