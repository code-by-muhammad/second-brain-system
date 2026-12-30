# Changelog

What changed for the people who use this software, newest version first. Each version links to its full notes with the measurements and the known limits. Dates are the dates of the published releases, in the order year, month, day.

## v0.2.22 - not released yet

[Full notes](docs/RELEASE-v0.2.22.md)

### Fixed

- A save no longer waits while a maintenance pass reads the notes. On a PC with a busy disk a pass took up to 20 minutes, and a save in that time was refused after 100 seconds.
- On Windows the background passes no longer run at the low disk priority that Task Scheduler gives them. On a busy PC the check of the search index took 14 seconds instead of running out of time.
- A save tries again for up to two seconds when another program has the same note open (Windows). It failed at once.

## v0.2.21 - 2026-12-30

[Full notes](docs/RELEASE-v0.2.21.md)

### Fixed

- An update no longer throws away what you wrote in the `second-brain` skill or inside the instruction block of an assistant. Text outside the two markers always stays. A block that you edited is kept as it is, and setup says so.
- When you removed one of the two session hooks, the next setup leaves it out.
- The background check of the search index opens only the notes that changed. On a PC with 12,760 notes and a busy antivirus it ran out of time every time, and nothing was repaired.
- `brain_health` shows the result of the last automatic index check. It said "not checked", next to the outcome of the first index run, even weeks later.
- A maintenance pass no longer ends with an error because another program reads its status file at that moment (Windows). The same holds for the background check of the index.

### Changed

- The reminder at the end of a Claude Code turn comes only after work that left something behind: a file changed with the editing tools, a commit, a pull request or a release. Reading and searching no longer cause it, and Claude Code no longer shows it as an error.
- The check after a setup tells an old instruction block, which needs a refresh, from one that you edited on purpose. It no longer passes a skill that no assistant can load, or hooks that are switched off.

### Added

- This changelog, a contributing guide, a short README, a page with all commands, and a private way to report a vulnerability.

## v0.2.20 - 2026-12-28

[Full notes](docs/RELEASE-v0.2.20.md)

- A search answers in seconds on a large set of notes. It took 45 to 89 seconds on a PC with 11,700 notes.
- `brain_cli.py eval` measures search with your own list of questions.
- Pictures, PDF, sound, video, canvases and bases synchronize with the notes.
- After three hours without a complete sync, the assistants tell you.
- The wiki compiler takes notes with a decision first and can run once an hour by itself.
- A saved milestone has a title, one spelling for a project, and links to the earlier milestones that it replaces or closes.
- About twenty more kinds of keys are refused in notes.

## v0.2.19 - 2026-12-24

[Full notes](docs/RELEASE-v0.2.19.md)

- A question about the present reaches the newest note on the subject.
- A capture waits for a maintenance pass instead of being lost.
- A server that uses far too much memory is stopped (Windows). A daily note that grows through the day no longer fills the memory.
- Contains [v0.2.17](docs/RELEASE-v0.2.17.md) and [v0.2.18](docs/RELEASE-v0.2.18.md), which were not published on their own: security fixes in filelock, and one large note no longer makes the server read a row for every pair of its parts.

## v0.2.16 - 2026-11-22

[Full notes](docs/RELEASE-v0.2.16.md)

- An update that fails goes back to the old version and checks that it runs.
- Fixes an index run that stopped moving.
- Runs on Linux without systemd, and connects Grok Bot. Contains [v0.2.14](docs/RELEASE-v0.2.14.md) and [v0.2.15](docs/RELEASE-v0.2.15.md), which were not published on their own.

## v0.2.13 - 2026-11-18

[Full notes](docs/RELEASE-v0.2.13.md)

- Corrections after the review of the unpublished v0.2.12.

## Earlier versions

| Version | Date | Main change |
|---|---|---|
| [v0.2.11](docs/RELEASE-v0.2.11.md) | 2026-11-17 | One end-to-end self-test for every device |
| [v0.2.10](docs/RELEASE-v0.2.10.md) | 2026-11-16 | Setup chooses the assistant for the wiki |
| [v0.2.9](docs/RELEASE-v0.2.9.md) | 2026-11-16 | The maintenance log no longer fills up |
| [v0.2.8](docs/RELEASE-v0.2.8.md) | 2026-11-16 | A fixed model and effort for the wiki |
| [v0.2.7](docs/RELEASE-v0.2.7.md) | 2026-11-16 | The wiki with Claude or Codex, on every system |
| [v0.2.6](docs/RELEASE-v0.2.6.md) | 2026-11-14 | Setup with one command |
| [v0.2.5](docs/RELEASE-v0.2.5.md) | 2026-11-13 | macOS 27 |
| [v0.2.4](docs/RELEASE-v0.2.4.md) | 2026-11-13 | macOS service inventory and newer dependencies |
| [v0.2.3](docs/RELEASE-v0.2.3.md) | 2026-11-05 | Working folder of the wiki compiler on Windows |
| [v0.2.2](docs/RELEASE-v0.2.2.md) | 2026-11-04 | Working folder of the Linux service |
| [v0.2.1](docs/RELEASE-v0.2.1.md) | 2026-11-04 | Linux service names |
| [v0.2.0](docs/RELEASE-v0.2.0.md) | 2026-11-04 | The service on Linux |
| [v0.1.9](docs/RELEASE-v0.1.9.md) | 2026-11-03 | A correction in the Windows process check |
| [v0.1.8](docs/RELEASE-v0.1.8.md) | 2026-11-03 | Stricter process control on Windows |
| [v0.1.7](docs/RELEASE-v0.1.7.md) | 2026-10-18 | Selected sources for the wiki |
| [v0.1.6](docs/RELEASE-v0.1.6.md) | 2026-10-15 | Checked wiki pages and safe updates |
| [v0.1.5](docs/RELEASE-v0.1.5.md) and earlier | 2026-10-14 | First versions |
