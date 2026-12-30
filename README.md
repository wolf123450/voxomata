# Voxomata

A hands-free voice conversation with Claude on Windows or a Mac, and a way to keep track of your projects and Claude
Code agents by talking. Press Start once and talk. The app waits for you to finish a thought, answers aloud,
and stops when you speak over it.

Voxomata is an unofficial app that works with Claude Code. It is not made or endorsed by Anthropic.

## Install a release

[Releases](https://github.com/wolf123450/voxomata/releases) has a zip file for Windows (NVIDIA GPU) and one for Apple silicon Macs.
Nothing has to be built, but `uv` and the Claude Code CLI are needed. To build the app yourself, see the next two sections.

1. Unpack the zip file in a place where the folder can stay.
2. Run the setup once. It gets the Python packages and speech models, several GB in all.
   - Windows: double-click `setup.cmd`.
   - Mac: type `bash ` in Terminal, drag `setup.sh` into the window and press Enter.
3. Open `voxomata.exe` or `Voxomata.app` in that folder. Keep it there, because it needs the files beside it.

The app is not signed by a registered developer. Windows can show a warning: choose **More info > Run anyway**. On a Mac, `setup.sh`
takes the download mark off `Voxomata.app`, because macOS blocks such an app otherwise. A company computer can still refuse it.

### Updates

The app looks for a new release on GitHub ten seconds after it starts and then every six hours. It downloads the new version and
gets its packages and models in the background. A bar at the top says when it is ready. It is installed when you press
**Restart now** or close the app, never during a call. **Settings > Updates** shows what is new, checks at once, and can turn the
automatic part off. Then the app only tells you.

- Your settings, notes, calls and models are in the folder (`voice_config.json`, `data`, `models`) and stay.
- The app checks the download against the checksum that GitHub lists. There is no separate signature, so an update is as safe as the
  GitHub account that publishes it.
- If a file cannot be replaced, the old version is put back. `logs/update.log` has the details.
- On a Mac, the new version can ask for the microphone again.
- A copy that you built from source only tells you about a new version. Pull the code and build it again.
- Version 0.1.0 cannot update itself. **To update by hand:** close the app, unpack the new version over the old folder and run the
  setup again. On a Mac, copy the new files with `ditto NEW-FOLDER OLD-FOLDER` in Terminal, because Finder would replace the whole folder.

## Run on Windows

For a Mac, see [Run on a Mac](#run-on-a-mac).

Double-click `Voxomata.cmd`, or add the app to the Start menu once:

```powershell
powershell -ExecutionPolicy Bypass -File add-shortcut.ps1
```

Then open Start, type "Voxomata", right-click it and choose **Pin to taskbar**. If the app is already open, a click on
the icon brings its window to the front. A rebuild keeps the shortcut and the pin. If you move this folder, unpin the app,
run the command again and pin it again.

**If you used this app as "Claude Voice":**

1. Close the old app, so that its preferences are complete and only one app uses the microphone.
2. Build the app again with the last command of this section.
3. Unpin the old icon from the taskbar. It still opens the old version.
4. Run the shortcut command above. It adds Voxomata and removes the old Start menu shortcut of this folder.
5. Open Voxomata from Start and pin it.

Your settings, history and models stay as they are. The first start copies the window's own preferences, such as the theme.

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

## Run on a Mac

**It has been run on one Mac, with a gateway.** It was written and tested on Windows. Use the checklist below.

You need an Apple silicon Mac with macOS 14 or newer, `uv`, Node, Rust, the Xcode command line tools
(`xcode-select --install`), and the Claude Code CLI. Screenshots and "open it in the desktop app" are not available on a Mac.

1. Check that Claude works in a terminal. If this fails, the app cannot work either:

   ```bash
   claude -p "say hello"
   ```

2. If you use a gateway, set it up now. See [Gateways and other providers](#gateways-and-other-providers).
3. In the folder of this repository, install the packages and download the models (about 2 GB):

   ```bash
   uv sync
   ```

   ```bash
   uv run python setup_models.py
   ```

   If `uv sync` reports a certificate problem on a company network, use `uv sync --system-certs`.

4. Build the app and open it:

   ```bash
   npm --prefix app install
   ```

   ```bash
   npm --prefix app run tauri build -- --bundles app
   ```

   ```bash
   open "app/src-tauri/target/release/bundle/macos/Voxomata.app"
   ```

5. Press Start call. macOS asks once whether Voxomata may use the microphone. Choose Allow.

The app uses the Python environment and models in this folder, so do not move or delete the folder. You can copy the app to
Applications. Build it again if you move the folder. In **Settings > Projects**, set the folder that holds your projects.

**The microphone gives no sound:** open System Settings > Privacy & Security > Microphone and turn on Voxomata, then restart
the app. A new build can count as a new app. If the switch is on but nothing is heard, remove the old permission and
open the app again:

```bash
tccutil reset Microphone com.local.voxomata
```

If you start the app from a terminal, macOS can ask for permission for the terminal instead.

### What to check on the Mac

Do these in order. `logs/voice.log` has the details, and `logs/engine.log` shows why the engine did not start.

1. The app opens from Finder, has the three round window buttons at the top left, and stops loading.
2. A call hears you and answers. Try it with headphones first, and then with the speakers after you turn off
   **I'm wearing headphones**.
3. Speed. Look for these lines in `logs/voice.log`, and send them along if it feels slow:
   - `speech recognition (mlx) loaded in …` and `the voice (cpu) loaded in …`
   - `recognized 3.1s of audio in …` : how long speech to text took
   - `made 2.4s of speech in …` : how long text to speech took. It must be clearly shorter than the speech
   - `first text …` : mostly Claude and the gateway, and `first audio …` : what you wait for in total
4. Names: add a name to **Words to listen for** and say it. Say nothing for a while: no words such as "Thank you" appear.
5. Ask "What's going on?", and something that needs a web search. A search that your gateway does not support must not end the call.
6. Start a session, let it ask you something, and answer it. Then send a message to a session that you opened yourself.
7. Quit the app during a call. Activity Monitor shows no `python` or `claude` of it, and `claude agents` still lists the session
   that you started.
8. Unplug a headset during a call and choose another microphone in the settings.

## Gateways and other providers

The app uses the same provider as your `claude` command: your Claude account, an API key, a gateway such as LiteLLM, or a
cloud provider. It takes the provider's variables from the `env` block in `~/.claude/settings.json`. This is the best place, because
background sessions read it as well:

```json
{
  "env": {
    "ANTHROPIC_BASE_URL": "https://YOUR-GATEWAY.example.com",
    "ANTHROPIC_AUTH_TOKEN": "YOUR-GATEWAY-KEY",
    "ANTHROPIC_DEFAULT_HAIKU_MODEL": "YOUR-HAIKU-NAME",
    "ANTHROPIC_DEFAULT_SONNET_MODEL": "YOUR-SONNET-NAME",
    "ANTHROPIC_DEFAULT_OPUS_MODEL": "YOUR-OPUS-NAME"
  }
}
```

- `apiKeyHelper` and `modelOverrides` in that file work too. No other setting from it reaches the voice conversation.
- On a Mac the app also reads these variables from your shell profile when you open it from Finder. A `CLAUDE_CODE_OAUTH_TOKEN` counts only in the `env` block.
- **Model names:** if the gateway does not know the names in the list, choose **Other** in **Settings > Claude > Model for the
  conversation** and type the gateway's name, or `sonnet` to use the name from the example above. **Model that delivers messages** is
  `haiku` at first, and **Settings > Agents** has the model for new sessions.
- **Web search** often does not work through a gateway. Claude then says so and goes on. To stop it from trying, turn off
  **Settings > Claude > Let Claude search the web**.
- If the gateway refuses requests because of unknown fields or beta headers, add `"CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS": "1"` to
  the `env` block.
- `claude auth login` does not help with a gateway. The app tells you to check the key instead, within a few seconds.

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
- "Look at my screen. What does this error mean?", "Send the Dispatcher a screenshot of this." Only on Windows. See below.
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

**In the desktop app** (only on Windows)**:** say "in the desktop app", or choose it in **Settings > Agents**. Claude Code can move a session
there only while it is not running, so the session works in the background first, where you can talk to it. It opens in
the desktop app when it finishes, or when you say "open it in the desktop app". After that the app can reach it only
once you have typed something there.

If the app says you need to sign in again, do what it says. With a Claude account, run `claude auth login` in a terminal and carry on talking. The voice app
uses the sign-in of the `claude` command, which is separate from the Claude desktop app's.

A project with its own git repository must be trusted itself, even if its parent folder is.

## Reading along with a session

Click a session in the **Agents** panel, or **Open session** on an update. It opens in place of the conversation, and a call
goes on while you read. You see what you and Claude wrote there, and each step it takes. Click a step for the command or change
and its result. New lines appear within about a second.

- **Show steps** hides the steps, so only the conversation is left. Questions and plans always stay.
- The search looks through what is loaded. **Load earlier** gets more.
- The box at the bottom sends what you type to that session. It does not need a call. The session gets the same line in front as
  when you speak.
- A session that you started from this app gets your text as the answer to its question. For any other session, answer questions
  and permission prompts where it runs. This view cannot approve them.
- The copy button at the top copies or exports what was said in the open session.
- Only sessions in the Agents panel can be opened. Projects that you hid are not there.
- Private files are not left out here, because only you see this view. Claude does not get it in the call.

## Looking at your screen

Only on Windows.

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
| Text to speech | Kokoro 82M | locally, on the GPU, or the CPU of a Mac |
| Conversation | `claude -p` with your CLI login or provider | Anthropic, or your gateway or provider |

Audio never leaves the computer. The transcribed text goes to Claude, and so does whatever Claude looks up to answer
you: project names, file paths, agent activity and file contents. Web searches go through Anthropic or your provider as well. Your home folder is shown to it as `~`.

**Settings > Projects** has hidden folders, which are never listed, read or spoken, and private file patterns
such as `.env`, which Claude cannot read in a call. Both cover the call only. Sessions follow your own Claude settings,
so put a rule there for files that no session may read.

The voice conversation reads files and web pages, and it can start sessions. Text in them could try to make it do
something you did not ask for. It is told to ignore such text, and Updates shows every session it starts and every
word it sends.

Past calls are in `data/calls`, notes in `data/memory.json`, updates and actions in `data/`, and logs in `logs/`. Your notes
go to Claude at the start of each call. A forgotten note is still in Updates and in the call where you said it, until you
clear or delete those. All stay on this computer. If your Claude settings have a key helper, `data/provider-settings.json` is a copy of
that line. Claude Code also keeps its own history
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

`logs/voice.log` shows for each turn how long the app waited, whether you sounded finished, how long speech recognition and
speech synthesis took, and how fast the reply was.

### Checks and releases

GitHub runs all tests on Windows and macOS after every push. To make a release, change the version and push that to `main`:

```powershell
uv run python scripts/version.py 0.2.0
```

If the tests pass, GitHub builds both apps and publishes them as a release with the tag `v0.2.0`. A push with a version that
already has a tag only runs the tests. Versions below 1.0 are marked as pre-releases. The notes are the titles of the commits since
the last release. Installed apps show them and update themselves to the release, so test it before you push. `.github/workflows/ci.yml` has the steps.

`server.py` is the earlier `ping` test for the Claude desktop app's voice mode, which cannot see local tools.
