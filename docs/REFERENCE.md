# Reference

Commands, private files and rules for a device that is already set up. To install or update one, read the [setup guide](SETUP-GUIDE.md).

## Commands

Run them with the Python recorded in `<runtime>/device.json` and `<runtime>/app/brain_cli.py`:

| Command | What it does |
|---|---|
| `health` | State of the service, the last automatic index check, maintenance and sync |
| `index status` | Compares the search index with the notes now. Read only |
| `index retry` | Indexes missing notes and repairs vectors. Add `--full` only for a stale checksum that a plain retry left |
| `service stop`, `service start` | Stops or starts the background service |
| `service recover` | Shows how to recover an interrupted service change |
| `eval` | Asks the service your own list of questions and measures the answers |
| `wiki status`, `wiki run`, `wiki retry`, `wiki lint` | The wiki compiler, on the maintainer only |
| `wiki schedule --limit 4` | One wiki run an hour with that many notes, at most 8. `--limit 0` ends it |

## The search index

The service compares the index with the notes about every 15 minutes and repairs what differs. `brain_health` shows the result of that check under `current_index_coverage`: `verified`, or the reason why it is not. After three hours without a check it says `not checked` and gives the last result as `last_check`. This check takes a note as unchanged while its size, its times and its file number are the same. That includes the time of the last change that NTFS, APFS and the Linux file systems keep beside the visible one. Some volumes do not keep that time, and on Windows a program that writes through mapped memory does not move it. So each check also reads again the 48th part of the notes that was not read for longest, so every note within about half a day in which the computer runs. On a very slow disk this takes longer: after 30 seconds no further one is started. A note that has to be read but cannot, because another program locks it or the disk fails, keeps the check from saying `verified` until it can be read. After a change to a very large note, such as the index page of the wiki, the check can say `needs review` for a few passes, until the search data of that note is built again. What it remembers is in `state/index-known-notes.json`; the file can be deleted at any time.

`index status` does the same comparison on request and reads every note for it. It checks the path and the SHA256 of every note, the indexed text, and the fingerprints, model and vector rows of every indexed piece. Equal row counts or an earlier success are not enough. Notes are never changed to make this check pass.

Only one process indexes at a time. Do not reset the database, copy it or its `-wal` file to another device, or edit a status file. If the index is lost, it is built again from the notes.

## A kept test for search

`eval` reads `state/search-questions.json`, asks the running service each question, and reports how many expected notes came back, how many were in the first three, and the median and slowest time. Run it before and after a change to search. The list is private to the device. Each row has this form:

```json
{"query": "...", "english_query": "...", "group": "...", "expect": ["beginning of a vault path"]}
```

## Project names

You can keep one list of project names in `02-Areas/AI-Memory/Project-Names.md`, under the heading `## Names`, one line for each project:

```text
- Harbor Kiosk: kiosk, harbor-kiosk app
```

`brain_context` gives the names to every assistant, and a capture under another spelling is saved under the one name. The first 100 projects count. A name that is not on the list is saved as given, and the receipt says so. An assistant on the maintainer can write this page with `brain_update_current`, but only when the owner asks for it.

## Paths in `brain_read`

`brain_read` takes the exact path of a note inside the vault, with or without `.md`, or a wikilink with the full path. It does not search for a file by its short name: use `brain_search` to find the path. In a plain path `#` is part of the name.

## `wiki lint`

`wiki lint` looks for the exact source text of every wiki claim, first in the current note and then in the Git history of the notes. The history search has limits: 15 seconds, 64 commits for a path, 256 Git commands, 16 MB in total and 2 MB for one version of a file.

When a limit or a Git error ends that search, the issue has the field `history_incomplete`, and the report gives the time used and the first reason. The claim is then neither proven nor disproven. A source that is missing now and has no proven earlier version stops the publication until a person has looked at it.

## Never

- Kill a process by an old PID, or edit a status to `verified`.
- Run a second Git sync beside the service, or a second timer for the wiki beside `wiki schedule`.
- Import many files while the service runs. Stop it, check that it has stopped, copy the files, start it, and wait until `index status` says `verified`.
