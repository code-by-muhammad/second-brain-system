# v0.2.20 release candidate

Six improvements to a brain that several assistants use all day. Basic Memory stays pinned to **0.23.2** and no dependency changes. See the [v0.2.19 changes](RELEASE-v0.2.19.md).

## A search answers in seconds

On an owner's PC with about 11,700 notes and 201,000 indexed pieces, a search took 45 to 89 seconds. The 6 to 11 seconds in the v0.2.19 notes were measured on a copy that ran at normal priority and had no cancelled searches, so they did not hold for the installed service. Five causes, all removed:

- A search that its client gave up on never ended. Cancelling it inside a database step leaves a session that does not finish closing (SQLAlchemy 2.1.4 with aiosqlite 0.22.1), and the server then kept one CPU core busy until it was restarted. Every later search took about three times as long. `brain_search` now runs to its end when its client gives up.
- Windows Task Scheduler starts the service at a low priority for CPU, disk and memory. The server now answers at normal priority, and indexes a changed note, one at a time, at that priority too. The repair, maintenance and wiki passes stay low.
- SQLite had no statistics on the table of indexed pieces and chose a slow way through it. The index repair pass now measures that table; it takes under 0.1 seconds.
- Only the first 256 MB of the index file was mapped into memory, and the 3,000 newest notes were read again for every search. The file is now mapped up to 2 GiB, which the system can take back at any time, and a note is read again only when its file changed. Other calls are answered while the notes are read.
- Other programs push the index out of Windows' file cache within minutes, and the next search got it back in small pieces, one after the other. On the installed service, with the four causes above removed, that search still took 20 to 35 seconds. A search now also has the file read once in order, beside its own work, unless such a read is already under way or the free memory is smaller than the file. With nothing else running that took 0.9 seconds on that PC's SSD, and 0.4 when nothing was lost; beside a search after a pause of ten minutes it took about 7.

Measured on the installed service of that PC, with its usual programs open and 50 kept questions, of which 32 carry an `english_query` and so are two searches: median 4.9 and 5.2 seconds in two runs, slowest 6.3 and 6.5. With the first four causes removed but without the read-ahead: median 5.3 and 4.2, slowest 24.3 and 21.0. The first search of a new server whose index was not in the file cache took 7 to 10 seconds with the read-ahead and 18 to 133 without it, six runs each, in turns. After four cancelled searches the server was idle again.

## A kept test for search

`brain_cli.py eval` asks the running service the questions in `state/search-questions.json` and reports how many expected notes came back, how many in the first three, and the median and slowest time. The list stays on the device. Run it before and after a change to search.

## A wiki page no longer takes the place of the note

The wiki compiler writes a source page for every note it reads, with only the note's title and links, and the index often puts that page above the note. On that PC the kept test found an expected note for 43 of the 50 questions on one day and for 38 on the next, after the hourly runs had added 56 such pages, newest notes first, and the list of project names had been saved. Newer notes on the same subjects are a part of that difference too. A search now gives the note, with its own title, in place of its source page. Such a result has no `snippet` when only the page was found: open the note. The page itself stays when the note is not in the index or no longer there. The pages anywhere under `02-Areas/AI-Memory`, such as the list of project names, are no longer added from the files as the newest or best worded note on a subject; the index still finds them, a few minutes after a change. On a copy of the same index, with the same questions: 42 of 50 instead of 38, and 24 in the first three instead of 20.

The expected notes of a question about the present grow old. When a newer note is the right answer, add it to the list.

## More kinds of credentials are refused

A capture, a derived page and a synchronized file are now also refused for the keys of about twenty more services, signed tokens (JWT), a password inside an address such as `scheme://user:password@host`, and quoted or short passwords after their label. On 11,966 real files the wider filter refused no file that the old one accepted. It is still a pattern filter: it lowers the risk and does not prove that a file has no secret.

## Attachments are synchronized, and a stopped sync is announced

- What Obsidian opens besides notes now synchronizes with them: pictures, PDF, sound and video up to 20 MB a file, and Canvas, Base and SVG files up to 2 MB, which are text: like a note they pass the credential filter, and changes made on two devices in different places are merged. One pass takes up to 20 MB of new files and the rest follows; a changed file always goes at once. A new file of another kind or size stays on its device and the status names it; it no longer stops the sync of all notes. The same holds for a known file that has grown too large.
- Each device tells its own clone, in `.git/info/attributes`, that media files are binary, so that Git changes no line end in them and never merges two versions into a third. A file in which an earlier checkout changed the line ends, and nothing else, is not sent back; the status names it.
- A new brain no longer ignores its `Attachments` folder. An older brain keeps the line `Attachments/**` in its `.gitignore` until the owner removes it on one device and commits that change.
- A pause names the first file it is about.
- When the last complete sync is more than three hours old, `brain_context` and each capture receipt carry a `sync_notice` with the reason, so that the next assistant tells the owner. `brain_health` shows `synced_at`.
- The [setup guide](SETUP-GUIDE.md) has the steps to restore the notes from the repository. On Windows a clone needs `core.longpaths=true`, or it can leave an empty folder, and `core.autocrlf=false` keeps every file as it was stored.

Pictures and PDF files are not read for credentials. Do not put a picture of a password in the notes.

## The wiki compiler takes decisions first

The queue followed the file names, so notes with a decision could wait for weeks. Notes with a decision and notes written by a person now come first, newest first; milestones without a decision come after them and may never be reached when more are saved than compiled. Search finds them without a page. As before, milestones of the project `Second Brain` stay out of the wiki, also when the list of project names maps another name to it.

`brain_cli.py wiki schedule --limit 4` lets the service of the maintainer start one run an hour with that many notes, at most 8, and `--limit 0` ends it. It is off until the owner runs it, and it replaces a timer or an automation in another app. Windows and macOS.

## Titles, project names and links between milestones

- A capture has its title in the front matter, so the index and Obsidian show it in place of a hash.
- The owner can keep a list of project names in `02-Areas/AI-Memory/Project-Names.md` (see the [reference](REFERENCE.md#project-names)). `brain_context` gives the names as `project_names`, and a capture under another spelling is saved under the one name. A name that is not on the list is saved as given, with a `project_notice` in the receipt.
- `brain_capture` takes `supersedes` and `closes`: paths of earlier notes that this milestone replaces, or whose next steps are now done. `brain_search` then shows `superseded_by` or `closed_by` on the earlier note.
- Next steps are plain list items. Nothing ever ticked the task boxes, so every task list counted them as open for ever.

Earlier captures are not changed.

## A start on macOS no longer fails now and then

A new process on macOS changes its shape for some milliseconds: first it is launchd's helper `xpcproxy`, then `python3.12`, and a framework Python, such as Homebrew's, then replaces itself by its app image, named `Python`. A start checks that the process is ours. It took one look in that time as final, so now and then it ended, for example with `A selected runtime process uses an unqualified image name`, although the service was coming up. The check now knows both names of the interpreter, and a process that launchd is still starting, or that cannot be read in that moment, is looked at again for up to 3 seconds; the check of the listener looks again once or twice. Every other refusal is as before.

Measured on one Mac on the process check alone, with a test service that launchd started 400 times for each version: the old check refused in 149 starts, 1 in the first run of 200 and 148 in the second, the new one in none.

The check after a setup now shows the last error line when the health command gives no answer.

## Upgrade

Place the verified, locally tagged checkout at `<runtime>/releases/v0.2.20` and run the same procedure as for v0.2.19. [Setup guide](SETUP-GUIDE.md#5-updating-a-device-that-already-runs-second-brain)

An installed v0.2.16 to v0.2.19 app qualifies through its own retained, verified checkout. The sealed predecessor catalog still lists v0.2.14 and v0.2.15 builds only, so keep that release folder in place until the upgrade has finished. Update every device soon after the first. An older version receives attachments, but it pauses, as before, when one is added or changed on that device; its notes follow after its update.

## Limits

- The first search after a start, or after a long pause, is slower than the next ones. The read-ahead is for Windows only: on macOS and Linux a second handle on the file, once closed, ends the locks that SQLite holds on it. It was not measured on a hard disk.
- A search that its client gave up on still uses the server until it ends.
- A renamed or deleted note still pauses the sync until a person reviews it; it is now named and announced. After the computer was off or asleep for hours, `sync_notice` can appear until the first pass, about 20 minutes.
- A PDF without binary content that was checked out with other line ends by an earlier version, or by a clone without `core.autocrlf=false`, pauses the sync when another device changes that same file. The pause names it and says that only its line ends differ; `git --literal-pathspecs checkout -- "<file>"` in the notes folder puts the shared one back, and the sync goes on. Keep a copy first if you changed those line ends yourself.
- On an upload slower than about 1 Mbit/s a pass with 20 MB of files can end before it is done, and the notes behind it wait; the notice names it.
- Every wiki run rewrites the wiki's index and log pages, and their thousands of pieces are indexed again in the background. In a wiki of 1,470 pages that took about half an hour after the run; until then `index status` says `needs review`.
- A stop or an update waits up to 300 seconds for a wiki run or a sync that is under way, and one call of the wiki assistant may take 480. It then ends without a change; run it again some minutes later.
- The scan for the newest notes takes a file as unchanged when its size and times are. A tool that changes a note at equal length and puts its old time back is seen by it only after the next start; the index is not affected.
- An earlier note is marked only when a capture named it, and only after the later one is indexed. A path with `[`, `]`, `#`, `^`, `%` or a backslash is saved as text and marks nothing. An earlier note that was moved without its links being updated loses its mark when the index is built anew.
- The limits of the newest notes in the [v0.2.19 notes](RELEASE-v0.2.19.md#limits) still apply.
- The Pillow exception still ends on 23 January 2027.

## Not verified

- No hosted lane upgrades a v0.2.16 to v0.2.19 device to this candidate. The hosted upgrade lanes still start from the older predecessors.
- A full rebuild of the search index from a restored repository. The restore of the notes themselves was checked: all notes came back, the same except for line ends.
