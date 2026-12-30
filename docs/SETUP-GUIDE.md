# Second Brain setup guide (v0.2.21)

One guide for a new device and for a device that already runs Second Brain. One command does the setup. This guide tells you what to prepare, what the command asks, and how to read its result.

You can run the command yourself, or give this file to the assistant on your computer. Any assistant that can run terminal commands will do. Say:

> Read this whole guide, then set up or update my Second Brain on this device with the one command in section 3. Ask me only for choices you cannot inspect. Do not skip a checklist line. At the end show me the acceptance check with every line as PASS, FAIL, WARN or MANUAL, and what you actually saw.

A chat without terminal access cannot do this.

## 0. What is proven for this version

| Path | Status |
|---|---|
| Fresh install, Mac, Windows x64, Ubuntu 24.04 with systemd | The service definitions are the same as v0.2.13. |
| Linux without systemd (container, tini, no user bus) | Supported by the user-space service in this release. |
| Update a v0.2.13 device whose service never registered | Supported when PID 1 is not systemd. See section 5. |
| Grok Bot on its computer | Supported when `~/agent-data/workflows` is present, or with `--clients grok`. |
| Notes kept on one device, no GitHub | Supported. Sync shows "off" and the check passes. |

Release identity. Tag `v0.2.21`. The setup command checks the commit of the checkout it runs. Software repository: `https://github.com/code-by-muhammad/second-brain-system` (public, no account needed).

## 1. Rules

- [ ] Inspect before changing anything. Never guess a path, an account or a role.
- [ ] One operation at a time. Do not run the command twice in parallel.
- [ ] A refusal is a result. Read the reason and fix that cause. Do not rewrite a command to get around it.
- [ ] Never print, copy or commit tokens, credential files, databases or note contents.
- [ ] Never delete, reset or force anything to make a step pass.
- [ ] Never copy another person's notes or settings to start a new brain.
- [ ] If the owner says the notes must not go to GitHub, that rule wins over everything here. Use `--local-only`.

## 2. Before you start

- [ ] Git is installed. Mac: `xcode-select --install`. Windows: `winget install --id Git.Git -e`.
- [ ] Mac only: install Homebrew Python 3.12 with `brew install --skip-link python@3.12`. Setup can use the installed formula from its Homebrew path.
- [ ] uv 0.9.16 or newer is installed. Mac and Linux: see https://docs.astral.sh/uv/getting-started/installation/. Windows: `winget install --id astral-sh.uv -e`.
- [ ] Open a new terminal after installing either tool. Windows: ordinary PowerShell, not Git Bash.
- [ ] Windows: run every command in this guide from ordinary PowerShell, never from a terminal inside the Claude desktop app. That app is packaged, and what is installed from inside it lands in a private copy that the background service cannot see.
- [ ] Decide where the notes live. It must be a plain local folder, not inside OneDrive, iCloud or Dropbox. A folder that does not exist yet is created for you with a blank starter layout.
- [ ] Obsidian is optional. Install it from obsidian.md if you want to read and edit the notes there.
- [ ] Updating an existing device: close other assistant sessions first (see section 5).

You do not need a GitHub account. Sync is an optional extra (section 6).

## 3. The one command

Mac and Linux:

When this release is published, download `setup.sh` or `setup.ps1` from the v0.2.21 GitHub release and check its SHA256 against the hash on that release page before running it. Until then, or when the checkout is already on the machine, run its setup directly. `<runtime>` is `~/.local/share/second-brain` unless `SECOND_BRAIN_ROOT` was set; on the Grok Bot computer it is `/home/box/.local/share/second-brain`.

```text
uv run --no-project --python 3.12 python -I -B "<runtime>/releases/v0.2.21/setup_device.py" --root "<runtime>" --yes --vault "<notes>" --role capture
```

Windows PowerShell, from the published `setup.ps1` or, with the checkout already at the release path:

```text
& uv run --no-project --python 3.12 python -I -B "<runtime>\releases\v0.2.21\setup_device.py" --root "<runtime>" --yes --vault "<notes>" --role capture
```

The command runs the checkout at `<runtime>/releases/v0.2.21` and checks that tag. A release folder kept from an earlier run must match that checkout. If any check fails, nothing runs. Options below are added after `setup_device.py`.

What it asks on a new device:

- [ ] The notes folder. Default: `~/Documents/Second-Brain` (Windows `C:\Second-Brain`).
- [ ] The role, only when the notes folder already exists. The first device that uses a set of notes is the `maintainer`. Every additional device is `capture`.
- [ ] A final "Continue?" after it shows what it will do.

What it does without asking:

- [ ] Builds its own Python environment. Nothing is installed into your system Python.
- [ ] Reads the system timezone.
- [ ] Downloads the local search model (about 130 MB). Search runs on your computer.
- [ ] Registers a background service that starts at login. On Linux with systemd as PID 1 this is the user unit. On Linux without systemd (PID 1 is tini or another supervisor, and there is no user bus) this is the user-space service, which also comes back after the host restarts.
- [ ] Connects every assistant it finds: the connection, the session hooks, the instruction block and the skill. Claude Code and Codex are found automatically. Grok Bot is found when `~/agent-data/workflows` exists. The instruction text is one shared protocol, written into each assistant's own file. What you wrote in these files stays (section 4, "Your own text").
- [ ] On a maintainer with no wiki assistant yet: records the assistant program that builds wiki pages when exactly one of `claude` and `codex` is installed. With both installed it asks you, or, when an assistant runs it, names the command to choose. Recording sends nothing (section 7).
- [ ] Runs the acceptance check and prints the result.

Options, added after `setup.sh` or `setup.ps1`:

| Option | Use |
|---|---|
| `--yes` | Accept every default without asking. For an assistant running it. |
| `--vault "<folder>"` | The notes folder. |
| `--role maintainer` or `--role capture` | Set the role yourself. On a device that is already installed as capture, `--role maintainer` makes it the maintainer, provided the notes have no maintainer yet (section 7). |
| `--wiki claude` or `--wiki codex` | Maintainer only: choose the assistant program that builds the wiki pages (section 7). Needed when both are installed, or to change the choice. Nothing is built by this. |
| `--clients "claude-code,codex,grok"` | Choose the assistants. Keep the quotes on Windows. Add `claude-desktop` for the Claude Desktop chat app, which must be closed while you run this. `grok` is Grok Bot. |
| `--no-hooks` | Leave out the Claude Code session hooks. |
| `--timezone Europe/Berlin` | Use this timezone instead of the system one. |
| `--local-only` | The owner wants no Git remote for these notes. Setup refuses to start if the notes folder has one, and the check fails if one appears later. |
| `--check` | Only run the acceptance check. Use it after a restart. |
| `--selftest` | After the check, run the end-to-end self-test (section 4). Works together with `--check`. |

A runtime folder other than the default: set `SECOND_BRAIN_ROOT` before the command. Default: `~/.local/share/second-brain` (Windows `C:\Second-Brain-System`).

Running the same command again is safe when this checkout matches the installed runtime. It adds whatever is missing, tries to start the service if it is not running, and runs the check. If the device already reports this version but `app/` does not match this checkout's manifest, the command stops and says the runtime was not switched. Put the corrected files in the next `releases/vX.Y.Z` folder and run that version's setup.

If an initial setup was interrupted, rerun its original release command with the same options. Setup resumes a matching initial installation using its recorded notes folder, role and client choices. Keep that release and its Python environment until setup finishes.

## 4. The device is done when this passes

The command ends with a list like this:

```text
PASS   service health: status running, version 0.2.21
PASS   Claude Code connection: points at this runtime
PASS   Claude Code instructions: one block matching this release
PASS   Claude Code skill: ...
PASS   Claude Code hooks: SessionStart and Stop, once each
MANUAL claude-code: fresh chat: ...
0 failed. Automatic checks passed; finish the MANUAL lines.
```

- [ ] No line says FAIL.
- [ ] Every WARN line is understood. "search index: needs review" right after a new install usually means that the first index is still running, which takes minutes for a few hundred notes and hours for thousands. Run the check again later: in the end it has to say verified. If it does not, see section 8.
- [ ] Maintainer only: the `wiki assistant` line is PASS and names the program. WARN means no wiki pages are built on this device, and the line itself says what to run (section 7). When setup could not settle the assistant by itself, it also repeats that at the end of its output; a run with `--check` does not. Leave it only if you do not want wiki pages.
- [ ] End-to-end self-test: run the command again with `--check --selftest`. Through the same connection an assistant uses, it lists the tools, reads health and context, saves one test milestone, reads it back and finds it by search. Six lines, all PASS, then `Self-test passed`. It is the same test on every device. It starts no assistant program and calls no remote model; its search step uses the device's own local embedding model, as every search does. It leaves one note in `00-Inbox/AI-Captures` per device (`Second Brain self-test <device id>`); repeating it adds nothing, and the note may be deleted.
- [ ] MANUAL, each assistant: open a new chat and ask it to call `brain_context`, search for a note you know, read it, and save one test capture. All four must work.
- [ ] MANUAL, restart: restart the computer, log in, wait a minute, then run the command again with `--check`. The service must be running without help.

A device with a FAIL line is not set up. Do not use it as if it were.

What each piece is, if you need to look:

| Piece | Where it lives |
|---|---|
| Connection (`second-brain` MCP entry) | `~/.claude.json`, `~/.codex/config.toml`, Claude Desktop config. On Linux and macOS the command is `<runtime>/bin/second-brain-mcp` with no arguments. Windows keeps the recorded Python. |
| Claude Code hooks | `~/.claude/settings.json` |
| Instruction block (between the two `SECOND-BRAIN` marker lines) | `~/.claude/CLAUDE.md`, `~/.codex/AGENTS.md`, or the shared rules file those load |
| Skill | `~/.claude/skills/second-brain/`, `~/.codex/skills/second-brain/`, or the shared copy those link to. Grok Bot: `~/agent-data/workflows/second-brain/SKILL.md` |
| Grok Bot registration spec | `~/agent-data/workflows/second-brain/mcp-registration.json`. Grok Bot does not load this file. The bot adds the one `second-brain` server (`command`, `args`, `env`) to the account. |

Your own text. Setup and updates write only the text between the two marker lines, and only while it is a text that a release installed:

- Everything outside the markers stays: your own rules in `CLAUDE.md` or `AGENTS.md`, and your own description and sections in the skill. This is the place for your additions.
- A block that you edited stays as it is; only an empty one is filled. Setup says `Left alone: ... The instruction block was edited here`, and the check shows a WARN. Compare it with `docs/AI-PROTOCOL.md` of the release, or move your additions below the END line, put the text of that file between the markers, and run the command again.
- When you removed one of the two Claude Code hooks, it stays out. To leave both out, use `--no-hooks`. To get both back, remove the other `brain_hooks.py` entry too and run the command again.

If your assistant files are links to one shared rules or skills folder inside your home folder, the setup follows the links and keeps one copy. It does not add a second block. A shared file outside your home folder is never written. Setup tells you it was left alone, and the check shows whether it is current.

## 5. Updating a device that already runs Second Brain

Run the verified v0.2.21 checkout at the exact path below. The wizard checks the local tag, checkout and manifest. Keep the interpreter recorded in `device.json` and the previous release checkout for rollback. The updater accepts the exact installed application map from a verified prior checkout or a complete map for that version in the candidate's sealed predecessor catalog. The catalog includes specific builds of v0.2.14 and v0.2.15.

Windows, macOS and Ubuntu with systemd use their existing registrations. A proven-unregistered Linux device without systemd can register its first user-space service in the same held transaction. Pass `--no-service` for a version change only on that proven-unregistered backend. A registered device needs its existing enabled service; an incomplete registration requires inspection before setup.

```text
uv run --no-project --python 3.12 python -I -B /home/box/.local/share/second-brain/releases/v0.2.21/setup_device.py --root /home/box/.local/share/second-brain --yes --role capture
```

Replace both copies of the runtime path on any other device. Then run the same command with `--check --selftest` instead of `--yes --role capture`. On Linux and macOS, Claude Code, Codex and Grok Bot each keep one entry whose command is `<runtime>/bin/second-brain-mcp` with no arguments. Do not register the Python inside a release folder. Codex may still have its own timeout and environment keys. Windows keeps the recorded Python.

Before:

- [ ] On a registered device, verify authenticated health on the old version and wait for its bootstrap and index worker to finish.
- [ ] The notes folder has no half-finished Git work (no staged files, no merge in progress).
- [ ] Close Claude Desktop and other assistant sessions. A settings file that changes during the update is left alone and reported. Running the command again finishes it.
- [ ] Keep the prior checkout and its recorded Python intact. An independently catalogued build can qualify the installed app when its retained checkout differs.

During:

- [ ] Wait for the result. Do not interrupt it. The service stops only after every check has passed.

If a v0.2.15 or older index worker is still live, setup defers before ending the old service. Wait for that pass to finish and rerun the same command. Check the private upgrade receipt if setup reports a recovery hold. Use its exact UUID and recorded controller Python with the verified v0.2.21 `update.py --recover --hold-id` procedure in [Device setup](DEVICE-SETUP.md#recovery).
- [ ] "Update deferred before a hold was created": nothing changed and the old version is still running. The reason is printed with it. Fix that cause and run the command again. A wiki run or a sync that is under way is such a cause too: run the command again ten minutes later.
- [ ] "Upgrade failed; previous runtime health verified": it rolled back and the old version is running. Keep the files under the runtime's `state` folder and get the reason before a second attempt.
- [ ] "Transaction outcome is uncertain": stop. Do not start, stop or delete anything. Ask the maintainer of this software.

After:

- [ ] The acceptance check passes (section 4), including a new chat in each assistant.
- [ ] The search index says verified. If the check shows a WARN for it after ten minutes, see section 8.

## 6. Optional: sync the notes with a private GitHub repository

Skip this if the notes stay on one device. Add it when you want a backup or a second device.

First device:

- [ ] Install the GitHub CLI and sign in as the owner of the notes: `gh auth login --web`, then `gh auth setup-git`.
- [ ] In the notes folder: `git init -b main`, set `git config user.name` and `git config user.email`, then review and commit the files.
- [ ] `gh repo create "<ACCOUNT>/<NOTES REPO>" --private --source "<NOTES FOLDER>" --remote origin --push`. Confirm on GitHub that it is private.
- [ ] Nothing else. The service notices the remote named `origin` and syncs on its own. The check line "notes sync" changes from "off" to "synced".
- [ ] The notes need a repository of their own. A notes folder that only sits inside another repository is never synced through it.

An additional device for the same notes:

- [ ] `gh repo clone "<ACCOUNT>/<NOTES REPO>" "<NOTES FOLDER>" -- -c core.longpaths=true -c core.autocrlf=false` first. Without the first setting Windows leaves the folder empty when one note's full path is 260 characters or longer; the second keeps every file as it was stored.
- [ ] Then run the one command with `--vault "<NOTES FOLDER>" --role capture`.

What is synchronized:

- [ ] Notes in the shared folders, and the other files Obsidian opens: bases, canvases, pictures, PDF, sound and video, in the shared folders or in `Attachments`. One file may be 20 MB (a base, canvas or SVG 2 MB), and one pass takes 20 MB of new files, so many pictures follow over several passes. Files that the `.gitignore` of the notes names are never synchronized: a brain that was started before v0.2.20 has a line `Attachments/**` there; when you want its pictures on all devices, remove it on one of them and commit that change yourself; the next sync sends it.
- [ ] Any other new file stays on the device where it is, and the notes go on. The "notes sync" line then says "synced; 1 file stays on this device only" with its name and the reason.
- [ ] A deleted or renamed note or file, and a change to a shared file outside the note folders such as `.gitignore`, stops the sync until you commit it yourself, so that a mistake does not reach the other devices. So do two different versions of one file. After three hours without a sync every assistant on that device tells you so and gives the reason.
- [ ] Pictures, PDF, sound and video are not read for passwords or keys. Do not keep a picture of one in the notes.

Restore the notes on a new computer, or check that you could:

- [ ] Clone them into an empty folder with the command above. `git -C "<NOTES FOLDER>" fsck` must report no error, and the number of `.md` files must match the other device.
- [ ] Then run the one command with `--vault "<NOTES FOLDER>"`. The search index is built again from the notes; it is not part of the repository.

Rules:

- [ ] One brain has exactly one maintainer. Every additional device is capture.
- [ ] Never sign in with someone else's GitHub account, and never push one person's notes to another person's repository.
- [ ] Do not run your own sync loop or scheduled push. The service is the only one that syncs.

## 7. Optional: wiki pages and the maintainer role

Saving, search and reading work without this section.

What the maintainer does. One device per set of notes is the maintainer. It links saved milestones into the daily notes, and it is the only device that may build wiki pages. With a single device, that device must be the maintainer.

- [ ] Check the role: the acceptance check prints `device record: version ..., role ...`.
- [ ] A single device that was installed as `capture`: run the one command again with `--role maintainer`. It stops the service, records this device as the maintainer in the notes (`02-Areas/AI-Memory/Wiki/Control.md`), and starts the service again. It refuses when the notes already name another device.
- [ ] The other direction, and moving the maintainer from one device to another, is not supported by the command. Ask the maintainer of this software.

What the wiki is. Topic pages that are compiled from your notes and saved milestones. Every claim names the note it came from. The pages are summaries; the original notes are never changed. Start page: `02-Areas/AI-Memory/Wiki/Index.md`.

Who writes the pages. The assistant program you choose, Claude (`claude`) or Codex (`codex`), whichever you have. It must be that assistant's own command-line program, installed and signed in on the maintainer device: `claude --version` or `codex --version` answers in a new ordinary terminal. The Claude desktop app alone is not that program.

- [ ] Each run sends a few of your notes to that assistant's provider under your own account, and it counts against your plan's usage. This is the only part of Second Brain that sends note text to a model provider on its own. (The optional sync in section 6 sends notes to your own repository, and what your assistant reads through the brain tools in a chat is part of that chat.) Decide first whether you want that.
- [ ] Choose the assistant. The one command does this by itself on a maintainer that has none recorded and exactly one of the two programs installed; it prints `Wiki assistant selected: <path>`. With both installed it asks in the terminal, and when nobody can answer it records nothing and ends with `Still open: No wiki assistant is selected` followed by the command to run. Then, or to change the choice, run the one command with `--wiki claude` or `--wiki codex`. Either way it only records the program's path and calls nothing. A recorded choice is never changed without `--wiki`.
- [ ] Check it: the acceptance check line `wiki assistant` is PASS with the program's path.
- [ ] Windows needs the real program file (`claude.exe` or `codex.exe`), not a `.cmd` or `.ps1` launcher. If the choice is refused for that reason, install the assistant's native Windows version.
- [ ] Model: Claude builds with `claude-opus-5-5` and Codex with `gpt-6.1-sol`, both at reasoning effort `high`, on every device, whatever that account's own default is. These are large models, so a run uses a noticeable part of a plan's usage. To use another: `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" wiki configure-model --executable "<path the setup printed>" --model <name> --effort <level>`. A model your account cannot use makes the run fail with the assistant's own message and publishes nothing.
- [ ] Build: `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" wiki run`. In PowerShell put `& ` in front of a command that starts with a quote. One run handles a few notes. Run it again for more. `wiki status` shows what is waiting. Notes with a decision and notes written by a person come first, newest first; milestones without a decision come after them.
- [ ] Build by itself, once an hour: `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" wiki schedule --limit 4`. The service then gives the assistant up to that many notes each hour (at most 8), with the same cost as a run by hand. `--limit 0` ends it. Nothing is scheduled until you run this. Use one schedule only: switch off any other timer or automation that runs the compiler. Windows and macOS.
- [ ] The assistant gets the note text on standard input, with none of your assistant settings, no hooks and no MCP servers. Claude runs with no tools at all and with file attachments switched off. Codex cannot be started with no tools: it runs in its read-only sandbox with every tool it lets us switch off switched off, and a few remain. If you want the model to have no tools at all, choose Claude. One exception with Claude: settings that an administrator manages for the whole computer (a company policy) still apply, including any hooks in them, and such a hook sees the note text. Second Brain cannot switch those off. On a company-managed computer, ask the administrator first or use Codex. Its answer is checked against the notes before any page is written.
- [ ] "model authentication/quota requires attention": sign in to that assistant, or wait for your usage to reset, then run `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" wiki retry` and `wiki run` again.

## 8. Troubleshooting

| What you see | What to do |
|---|---|
| "Missing: git" or "Missing: uv" | Install it (section 2), open a new terminal, run the command again. |
| "This Mac has no Python 3.12 that can run both the service and the search index" | Run `brew install python@3.12`, then the command again. |
| "Release check failed" | Stop. The download is not the reviewed release. Keep the folder and tell the maintainer of this software. |
| "The installer stopped: ..." | The text after the colon is the reason. Keep everything as it is. Do not run the installer a second time over a half-finished install without reading the reason. |
| "Client file is linked" | An assistant settings file (connection or hooks) is a link. Replace it with a regular file. |
| "Left alone: ... leaves the home folder" | An instruction or skill file is a link that points outside your home folder. Setup never writes there. Put the shared copy inside your home folder, or make the file a regular one, and run the command again. |
| "Left alone: ... loaded from more than one file" | The instruction block exists twice. Remove one copy so exactly one BEGIN and one END marker remain, then run the command again. |
| "Existing second-brain entry belongs to another or unknown runtime" | An older Second Brain connection points somewhere else. Remove that one entry from the assistant's settings, then run the command again. |
| "Startup readiness failed" during an update | The new version did not answer in time. Read the last line. "Upgrade failed; previous runtime health verified": the old version was put back and is running, so run the command once more; if it fails a second time, stop and send the full output to the maintainer of this software. Any other last line ("recovery is incomplete", "outcome is uncertain"): stop, change nothing and send the full output. |
| "Python launcher/base pair disagrees", or the tools fail only inside the Claude desktop app on Windows | Something was installed from a terminal inside that app. Run setup from ordinary PowerShell. Ask before renaming or removing the private Python copy the app made. |
| "Left alone: ... The instruction block was edited here", or WARN "block was edited on this device" | Somebody changed the text between the two marker lines, and setup kept it. The assistant works, but it may miss a rule of this release. See "Your own text" in section 4. |
| "the policy at the start of a session is off", or "disableAllHooks" | Claude Code is not told about your notes when a session starts. If that was not on purpose, remove the other `brain_hooks.py` entry, or the `disableAllHooks` line, from `~/.claude/settings.json` and run the command again. |
| "has no readable name and description" | The skill file lost its first lines. Move the file away and run the command again, then put your own text back below the END line. |
| "block is from an earlier release", or a skill that "is from an earlier release" | The file was not refreshed, for example because it was open during the update. Run the command again. |
| "Codex skill: separate copies" | Two copies of the skill exist, in `.codex/skills` and `.agents/skills`. Keep one, move the other to the Recycle Bin or Trash, and run the command with `--check`. |
| "Claude Desktop is open" | Close it, or leave `claude-desktop` out of `--clients`. |
| FAIL on a connection, hooks, instructions or skill line | Close that assistant, run the command again, then open a new chat. |
| The assistant cannot see the `brain_` tools | It was open during setup. Restart it and open a new chat. |
| Port 8765 is in use | If Second Brain already holds it, this device is already installed. If another program holds it, stop and ask. |
| "search index" is on WARN | Search can miss notes; the word in brackets is the reason. While the first index runs, wait: about 4,400 notes took two hours on an M3 Pro. Later the running service checks again 15 minutes after the previous index worker finishes, and it can take several passes to catch up, for example after a very large note changed. `brain_health` shows the last of these checks with its time under `current_index_coverage`. `status_time_limit` or `TimeoutExpired`: only the check by hand ran out of time, on a slow disk. Then `verified` in `brain_health`, with a time after your last change to the notes, counts instead, and nothing needs a repair. `note_encoding_invalid`, `note_size_limit`, `linked_note`, `non_regular_note`, `offline_note`, `linked_directory`, `offline_directory` or `unreadable_directory`: one note or folder is the cause, and a retry stops there again. The check does not name it, so begin with what was added last and put it right first. For any other reason, or when the index does not catch up, run `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" index retry` with no extra options. Let it end by itself, then check `index status`. Use `index retry --full` only when `stale` stays above 0 after a plain retry. |
| "maintenance: needs attention: Operational log rotation is deferred" | A `service-*.log` file in the runtime's `logs` folder is over 5 MB. Before v0.2.9 this was almost always `service-maintenance.log`; since v0.2.9 that file is no longer written or counted, so update and run the command with `--check` again after the next background pass, at most about fifteen minutes later. If the line stays, another log is the large one: keep it and ask the maintainer of this software. |
| "wiki assistant: none selected" or "Still open: No wiki assistant is selected" | Maintainer only. Both `claude` and `codex` are installed and nobody chose, or neither was found as a program. Run the command with `--wiki claude` or `--wiki codex`. If neither is found, install one first (on Windows the native `.exe`, not a `.cmd` launcher) and check that its `--version` answers in a new ordinary terminal. Wiki pages are optional; everything else works without this. |
| "wiki assistant: the recorded choice cannot be used (...)" | The text in brackets is the reason; usually the assistant program was moved or removed after it was chosen. Run the command with `--wiki claude` or `--wiki codex`. |
| "wiki assistant: ...; the last wiki run needs attention" | An earlier `wiki run` stopped, for example because no assistant was chosen yet. Run `"<DEVICE PYTHON>" "<RUNTIME>/app/brain_cli.py" wiki status` to read why, fix that, then `wiki retry`, and run the command with `--check`. |
| A `self-test` line says FAIL | The text after it is the reason. "connection" or "tools": the service is not answering; run the command with `--check` and fix what it shows first. "save": the notes folder cannot be written. "search" alone: the note was saved and read but not found; run it once more after a minute, and if it stays, send the full output to the maintainer of this software. |
| "notes sync: needs attention" | Read the text after it. Usual causes: no network, the GitHub sign-in expired, or other uncommitted files in the notes folder. |
| "notes sync: paused" | The text after it says what blocks the sync: a conflict between two devices, files you staged yourself, or a deleted or renamed note. Nothing is lost. Clear that in the notes folder with Git and the sync resumes. |
| After a restart the service is not running | Mac: `launchctl list | grep second-brain`. Windows: the task `SecondBrainLocalService`. Linux with systemd: `systemctl --user status second-brain.service`. Linux without systemd: `~/.config/second-brain/boot-start`, then run the command with `--check`. On a host that runs neither `~/.profile`, crontab, nor an autostart runner, the assistant command `<runtime>/bin/second-brain-mcp` runs that same boot check before it connects. |
| "The inherited runtime directory is not this user session" or "This native backend requires Ubuntu24.04/systemd255" on v0.2.13 | Update to v0.2.21. Those refusals stay on a host whose PID 1 is systemd. A host whose PID 1 is not systemd uses the user-space service instead. |
| "already reports version ..., but the installed runtime does not match" | This checkout is the same version as the device, and `app/` is an older build. The command changed nothing. Install it as the next version under `releases/` and run that setup. |
| "Grok Bot connection" fails, or the bot has no `brain_` tools | The spec at `~/agent-data/workflows/second-brain/mcp-registration.json` must be the only `second-brain` server. Add that command, args and empty env in the Grok Bot account, then open a new chat. Delete that workflow folder only when it points at this runtime and you want the assistant removed; setup writes it again when Grok Bot is selected. |

`<DEVICE PYTHON>` is the `python` value in `<RUNTIME>/device.json`.

## 9. Never

- [ ] Editing `device.json` or files under `state` by hand.
- [ ] Copying a database, token, index or Python environment from another device.
- [ ] Two maintainers for one set of notes.
- [ ] Deleting the folder of the version you just updated from.
- [ ] Running the upgrade test scripts in the repository on a device you use. They are for disposable test machines.
- [ ] Sharing files from the runtime folder. They hold your local credential.
