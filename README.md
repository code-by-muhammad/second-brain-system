# Shared Second Brain

One memory for all your AI assistants, kept as plain Markdown notes on your own computers.

Claude Code, Claude Desktop, Codex and Grok Bot connect to a small local service. They search your notes, open the originals, and save what was decided. The notes stay ordinary files that you can read and edit in [Obsidian](https://obsidian.md) or any editor. A private Git repository, if you want one, carries them between your devices.

## Get started

You need Git, [uv](https://docs.astral.sh/uv/getting-started/installation/) 0.9.16 or newer, and a plain local folder for the notes (not in OneDrive, iCloud or Dropbox).

1. Open the [latest release](https://github.com/code-by-muhammad/second-brain-system/releases/latest) and copy the command for your system. It downloads the setup script, checks its SHA256 and starts it.
2. Answer its questions: the notes folder and, for a folder that already has notes, the role of this device.
3. Read the list at the end. Every line says `PASS`, `WARN`, `FAIL` or `MANUAL`. The device is ready when nothing says `FAIL`, the search index was `verified` at least once since the setup (in this list, or in `brain_health`, which shows the last background check with its time), you know the reason for any other `WARN`, and you have done the `MANUAL` lines. The first index takes minutes for a few hundred notes and hours for thousands; run the check again then. Later the index can say `needs review` for a while, because notes keep changing.

The same command adds a second device or repairs an incomplete setup. The [setup guide](docs/SETUP-GUIDE.md) explains each step, updates, sync, a restore and the usual problems. You can also give that guide to an assistant with terminal access and let it do the work.

| System | Background service |
|---|---|
| Windows x64 | A task of your user |
| macOS, Apple silicon or Intel | A launch agent |
| Linux x64 with systemd (Ubuntu 24.04) | A user unit |
| Linux x64 without systemd (containers) | A service in user space |

## What an assistant can do

| Tool | What it does |
|---|---|
| `brain_context` | Gives the working rules, the current project names and a notice when notes have stopped syncing. Called at the start of a session. |
| `brain_search` | Finds notes by meaning and by words, and marks a note that a later one replaced. |
| `brain_read` | Opens one note by its exact path. |
| `brain_capture` | Saves one milestone with its source, decisions and next steps, and returns a receipt. |
| `brain_update_current` | Updates a summary page on the maintainer device, only with sources and only if nobody changed the page in between. |
| `brain_health` | Reports the state of the service, the index and the sync. |

No other tool is offered. An assistant cannot delete a note. It can save new milestones in `00-Inbox/AI-Captures`. On one device only, the maintainer, it can also update summary pages: the pages in `02-Areas/AI-Memory`, a page `AI-Memory.md` in a folder under `01-Projects`, and `Maps/AI-Context.md`. It cannot change the wiki in `02-Areas/AI-Memory/Wiki`: those pages belong to the wiki compiler. An update replaces a summary page as a whole, so keep your own text in other notes. The service itself adds links to new milestones to your daily notes.

## How it works

```text
AI assistant -> small adapter -> local service, 127.0.0.1 only, with a password
                                   |                |
                            Markdown notes    search index and model
                                   |
                    one background pass: links, checks, Git sync
                                   |
                      your private notes repository (optional)
```

Three decisions shape the design:

- **The notes are the truth.** The search index is built from them and can be built again at any time. Saved milestones are never rewritten; a later one names the earlier one that it replaces.
- **Search leads to the original.** A search result is a pointer. Assistants are told to open the dated note before they rely on it.
- **The wiki is a map.** One device, the maintainer, can let Claude or Codex write topic pages from the notes. Every claim there quotes its source word for word, and the quote is checked before the page is published.

## What leaves your computer

Search runs on your computer with a local model of about 130 MB, and no cloud key is needed. Note text leaves the computer in three cases:

- An assistant uses the tools. What it gets is then part of your chat with that assistant's provider: at the start of a session the beginning of your context page, your profile page and the wiki index, your project names and the path of the notes folder, later the excerpts of a search and the notes that it opens.
- You connect the notes to a Git remote. Use a private repository.
- You turn on the wiki compiler. It sends a few notes at a time to Claude or Codex under your own account. It is off until you start it.

What an assistant saves, what Git sync sends and what the wiki compiler sends is refused when it looks like it holds a password or a key. This is a pattern filter: it lowers the risk and proves nothing. Search and reading have no such filter, so an assistant can see a password that you wrote in a note. See [SECURITY.md](SECURITY.md).

## Documents

| Read | When |
|---|---|
| [Setup guide](docs/SETUP-GUIDE.md) | Install, update, sync, restore, troubleshooting |
| [Reference](docs/REFERENCE.md) | Commands, settings files, the search test, project names |
| [Device guide](docs/DEVICE-SETUP.md) | The installer and updater in detail, recovery after a failed update |
| [Verification](docs/DEVICE-TESTING.md) | What the tests prove and what only a real device can prove |
| [Changelog](CHANGELOG.md) | What changed in each version |
| [Security](SECURITY.md) | How to report a vulnerability, the security profile |
| [Contributing](CONTRIBUTING.md) | How to report a problem or send a change |

## Help

Run the setup command again with `--check`. It changes nothing and names what is wrong. If the [troubleshooting table](docs/SETUP-GUIDE.md#8-troubleshooting) does not help, open an [issue](https://github.com/code-by-muhammad/second-brain-system/issues) with that output. Do not paste notes, tokens or files from the runtime folder.
